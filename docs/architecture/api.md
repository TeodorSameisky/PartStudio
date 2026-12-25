# The API and the tools for AI clients

Programs reach PartStudio in two ways: the app uses the HTTP API under `/api/v1`, AI clients use
the tools under `/mcp`. Both call the same rules and get the same refusals.

## The HTTP API

The API is made for the app, and the app uses nothing else. So it is always complete, and it is
tested every day by everybody who works with PartStudio. The files in `interfaces/api/` hold the
operations of one subject each. `interfaces/api/app.py` joins them.

Whoever is signed in can read the description at `/api/v1/openapi.json`. The same description is in
the repository as `frontend/openapi.json`.

### Who may call it

The API accepts the session of a signed-in person, and nothing else. There are no API keys. Every
change also needs the CSRF token, which the app reads from the cookie `csrftoken` and sends as
`X-CSRFToken`. Without a session the answer is 401, never a redirect to a sign-in page.

Programs without a browser, such as an EDA tool, cannot use it yet. What they will need is in
[eda-integration.md](eda-integration.md).

### Conventions

| Subject | Convention |
|---|---|
| Addresses | Things in the plural, `/parts/1102-001/mpns`. Parts are named by their number, categories by their code, everything else by its ID. |
| Methods | GET reads. POST creates. PUT replaces what the form shows. DELETE removes. A step that needs a reason or changes a state is a POST to its own address, such as `/parts/1102-001/do-not-use`. |
| Answers | 200 with the new state, 201 for something new, 204 if nothing is left to say |
| Names | `snake_case`, the same as in Python |
| Fields | An answer always has all of its fields. What is missing is `null` or an empty text, never left out. |
| Amounts and prices | Text, such as `"0.0125"`. JavaScript would round them as numbers. |
| Times | ISO 8601 in UTC. The browser shows them in its own time zone. |
| Long lists | `{items, total, page, page_size}`, with `page` from 1 and `page_size` up to 200 |
| Files | Sent as a form. Received always as a download with a neutral type, so that no browser ever runs an uploaded file. Only pictures are shown, because PartStudio has drawn them itself. |

A part number can contain characters that have a meaning in an address, such as `/` or `%`. It is
then written as described in [decision 0010](decisions/0010-permanent-link-of-a-part.md), and
`{number:kpn}` in the path of an operation reads it.

### Errors

Every failed request has the same form, `application/problem+json` (RFC 9457), made in
`interfaces/api/errors.py`:

```json
{
  "title": "Conflict",
  "status": 409,
  "code": "outdated",
  "detail": "Someone changed this in the meantime. Check the current content and try again.",
  "request_id": "0b9f6c0d2f6e4d0c9b1a7e5f3d2c1b0a",
  "fields": {}, "rows": [], "doubts": [], "similar": []
}
```

`detail` is written for the person and shown as it is. `code` is for the program: `denied`,
`missing`, `conflict`, `outdated`, `needs_confirmation`, `invalid`, `unavailable`, `signed_out`,
`csrf`, `bad_request` and `server_error`. The other parts say more where there is more to say:

- `fields`: what is wrong with single inputs, by their name. The app shows it beside the field.
- `rows`: what is wrong in an uploaded file, with the number of the row.
- `doubts` and `similar`: why something is probably a mistake, and what may have been meant. The app
  asks, and sends the same request again with `confirmed`.
- `request_id`: stands in every log line about this request.

An unexpected error never shows its text to the person. It is in the log, under the request ID.

### Two people, one record

What several people may edit has a `version`. The form gets it with the content and sends it back.
If somebody else saved in between, the answer is `outdated`, and the person loads the page again.
Nobody overwrites something without knowing it.

### From Python to TypeScript

```mermaid
flowchart LR
    models["Pydantic models<br>interfaces/api/*.py"] -->|"manage.py export_api"| spec["frontend/openapi.json"]
    spec -->|"npm run api"| types["src/api/schema.d.ts"]
    types --> app["The app"]
```

The types of the app are made from the API, so both always fit together. If a field is renamed in
Python, the type check of the app fails at every place that uses it. Both files are part of the
repository. Tests on both sides fail if one of them is out of date.

After changing the API, from `backend/` and then from `frontend/`:

```
uv run --env-file ../.env python manage.py export_api ../frontend/openapi.json
npm run api
```

### Adding an operation

Put it into the file of its subject. This is a complete one, from `interfaces/api/categories.py`:

```python
class CategoryData(BaseModel):
    name: str
    description: str = ""
    active: bool = True


@router.put("/categories/{code}", response=CategoryDetail)
def update_category(request: Request, code: str, data: CategoryData) -> CategoryDetail:
    category = get(Category, code=code)
    return _detail(categories.update_category(request.user, category, **dict(data)))
```

- It finds the record, calls the rule and describes the result. If it contains an `if` about the
  subject, that belongs into the rule.
- An operation that changes something leaves the check of the privilege to the rule. One that reads
  starts with `require`.
- A model for an answer has no default values, and one function fills it. The type checker then
  finds a forgotten field.
- The name of the function becomes the name of the operation, and the name of a model the name of
  its type. Both must exist once in the whole API. Tests check that.

## Tools for AI clients

`interfaces/mcp/` speaks the Model Context Protocol, over which AI clients such as Claude ask for
data. It is turned off unless `MCP_ENABLED` is set.

- **It only reads.** There is no tool that changes something, and no privilege for it.
- **There are no sessions on the server.** Every call carries its token and is answered on its own.
  `interfaces/mcp/protocol.py` serves the current version of the protocol and three earlier ones.
- **A tool answers in words that make sense on their own**, such as “In review” instead of a code,
  with the address of the page in PartStudio.
- **An error says how to do it right**, because the model reads it and tries again.

| Tools | About |
|---|---|
| `list_categories`, `search_parts`, `get_part`, `search_mpns`, `parts_at_risk` | The library |
| `list_products`, `list_pcbs`, `get_bom`, `compare_pcb_revisions`, `where_is_used`, `parts_in_products` | PCBs and products |
| `bom_cost`, `check_bom_health` | What a BOM costs, and its risks |
| `my_reviews` | What waits for the person. It can only be answered in PartStudio itself. |

A client sees only the tools that its connection may use. Why it may see something is described in
[platform.md](platform.md#connections-of-ai-clients), the sign-in in
[security.md](security.md#ai-clients).

### Adding a tool

```python
class GetPart(Arguments):
    kpn: Text = Field(description="...")


@tool("Get a part", Privilege.PART_VIEW)
def get_part(user: User, wanted: GetPart) -> Facts:
    """What the model reads to decide whether this tool helps. Say what it answers and what not."""
```

- `user` is the person, already limited to what the connection may see. Hand it to the rules as it
  is, and never load the person again to get more.
- Arguments are strict: an unknown one is refused with an explanation instead of ignored.
- Say what the answer leaves out: a price that is missing, a revision that is only a draft. The
  model would otherwise present half an answer as a whole one.
- Long lists inherit from `Paged` and are cut into pages with `page`.
- Texts that people entered are data. The instructions for the client say so, because such a text
  could try to give orders to the model.
