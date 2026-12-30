# The app in the browser

A React app in TypeScript, in `frontend/`. Vite builds it to static files, and Django serves them
together with everything else. There is no second server.

## Parts of the app

```
src/api        the client, the cache, and the types made from the API
src/app        addresses, frame with navigation, session, search dialog, error pages
src/features   the pages, one folder per subject: parts, cad, mpns, products, pcbs, reviews ...
src/panel      the page that KiCad shows in its panel “Remote Symbols”
src/ui         buttons, fields, tables, dialogs. They know nothing about parts.
src/labels.ts  the words for every code that the API sends
src/format.ts  numbers, dates and money, written the same way everywhere
src/styles     colours, sizes and the basic look
```

`src/main.tsx` starts the app and `src/panel/main.tsx` the page for KiCad, both with `src/mount.tsx`.

`src/ui` may not import from `src/features` or `src/app`. Biome refuses it. What several features
need, such as the history of an item or the list of names, lies in `src/features/shared`.

The app uses few libraries, each for one job:

| Library | Job |
|---|---|
| React | The pages |
| TanStack Router | Addresses, checked by the compiler, and loading what a page needs |
| TanStack Query | Asking the server and keeping the answer |
| Base UI | Behaviour of dialogs, tooltips and lists for keyboard and screen reader. The look is ours. |
| openapi-fetch | Requests with the types of the API |
| lucide-react | Icons |
| three.js | The 3D view of a footprint. It is large, so it is loaded only when somebody opens such a view. |

There is no library for state, forms, tables or styles. What PartStudio needs of these is small and
lies in `src/ui`.

## Data

**The server knows, the app asks.** The app keeps no data of its own. It shows what the server said
last. An answer that is older than five seconds is asked for again as soon as a page needs it.

**After every change everything visible is asked for again.** One approval can alter a part, its
MPNs, the inbox and the health of a board. Instead of a list of what depends on what, `src/api/cache.ts`
marks all answers as old after every successful change. That costs a few small requests, and nobody can
forget one. An answer that is expensive and does not change this way is left out with
`meta: { kept: true }`.

**Rights and rules are never repeated.** The app does not know why somebody may approve something.
The API says which steps are possible, and the page shows these buttons. `useMay` only hides what
would be refused anyway.

**Errors have one form.** `src/api/client.ts` turns every failed request into an `ApiError` with the text of
the server. A 401 leads to the sign-in page and back again; the page in KiCad does something else there, so
each of them says with `whenSignedOut` what happens. If the server cannot be reached, the app tries twice
more and then says so.

## Addresses

`src/app/routes.tsx` lists all pages with what they need. A page starts to load when the pointer rests
on a link to it.

**What is shown is in the address.** Filters, sorting, pages and tabs are part of it, in a readable
form such as `/parts?category=1102&sort=-description`. So a list can be sent as a link, and the back
button works. `src/app/address.ts` reads and writes them, and drops what makes no sense.

The backend links to these pages too, from the search, the audit log and the answers for AI clients. Its
addresses are in `interfaces/links.py`, and a test compares both lists.

**The address of a part never changes.** See [decision 0010](decisions/0010-permanent-link-of-a-part.md).

## A page

```tsx
const route = getRouteApi("/parts/$kpn");

export function PartPage() {
  const { kpn } = route.useParams();
  const { data: part } = useSuspenseQuery(partQueries.one(kpn));
  return (
    <Page title={part.kpn} lead={part.description} trail={[<Link to="/parts">Parts</Link>]}>
      <Section title="MPNs">...</Section>
    </Page>
  );
}
```

- The queries of a subject are in its `queries.ts`. The route loads the main one before the page appears.
  Slower ones start there too, and their section shows that it is loading.
- A page that changes to another item, such as the next part, is built anew. Nothing that was open or typed for
  the last one stays, so no page has to reset its own state.
- `Page` gives every page the same head: the way back, title, a line about it, status, and tools on
  the right. It also sets the title of the tab.
- A page never formats a date or an amount itself, and never writes the word for a code. That is what
  `src/format.ts` and `src/labels.ts` are for.

### Adding a page

1. Write its queries in `queries.ts` of its feature.
2. Write the page, made of `Page`, `Section`, `Table` and the other parts of `src/ui`.
3. Add the route in `src/app/routes.tsx`, with a check of its search parameters. The page is loaded
   with `lazyRouteComponent`, so people only download what they open.
4. If the backend links to it, add it to `interfaces/links.py`.
5. Add it to the list in `frontend/e2e/pages.spec.ts`. The test opens every page wide and narrow, light
   and dark, and checks its accessibility. It fails if a page is missing in the list.

## Forms

`useForm` in `src/ui/Form.tsx` holds the values, sends them and shows what came back.

**The server checks the values, and only the server.** It knows all rules and explains them. An answer
with errors names the fields. Each error appears beside its field, the first wrong field gets the
focus, and an error disappears as soon as its field is changed. Checking the same rules in the browser
too would mean two versions of them.

Unsaved text is not lost by accident: whoever leaves a changed form is asked first.

A text that can have images is an `ImageText` (`src/ui/ImageText.tsx`). The images are a value of the
form like any other and are sent together with the text. So nothing is uploaded before somebody
presses the button, and nothing has to be cleaned up if they do not.

**Files** are chosen or dropped in a `FilesField`, or on a whole area with `useDrop`. They are values of a form
too. If the server is not sure what is meant, for example because a name is known already, it asks, and the same
files are sent again with the answer (`src/features/cad/Upload.tsx`).

## Drawings

The server draws symbols and footprints as SVG and says where each pin and pad is
([decision 0014](decisions/0014-our-own-pictures-of-cad-data.md)). `src/features/cad` shows them:

- A `Drawing` stands in a `DrawingGroup` with those that belong to it: a symbol and its footprint, or a
  version and the one before it. Whoever points at a pin in one of them sees it in all, also if its pad has
  another number.
- **The pin itself changes its colour.** It is drawn once more in blue above the drawing, with its number
  and name. There is no frame around it and no background behind it.
- A text can light up pins as well, with `useMarker`. The findings of the convention check do that.
- The places of the pins are asked for when the pointer or the focus comes close, so a long list of drawings
  stays fast. Findings further down a long page are loaded when somebody scrolls to them (`useSeen`).
- A 3D view can be turned with the pointer, and in its large window also with the arrow keys.
  `src/features/cad/model-view.ts` is the only file that knows three.js.

## The page in KiCad

`src/panel` is a second, small page with an entry of its own (`frontend/panel.html`). It uses the same drawings,
fields and colours as the app, but it has no navigation and no links, because KiCad could not come back from
them. It never loads itself again: KiCad has to do that, because it brings the sign-in each time.
`src/panel/kicad.ts` speaks with KiCad, see [kicad.md](kicad.md#remote-symbols-panel).

It is also the only page whose tabs have no address, because nobody can see one there. They are the `Tabs` of
`src/ui`. Everywhere else tabs are links, which a page gets as `tabs`.

## Design

PartStudio is a tool that people use all day. The design is calm, so that the data stands out.

1. **Colour only carries meaning.** Green, amber and red stand for a status, blue for what somebody points
   at: the focus of the keyboard, and a pin in a drawing. People without a picture have circles in different
   colours, to tell them apart. Nothing is coloured to look nice. There are no gradients, badges or accent
   colours.
2. **Status is a dot and a word.** Never the colour alone, because not everybody sees it.
3. **Thin lines and space instead of boxes.** Sections are separated by their headings.
4. **Icons for tools, words for decisions.** Edit, history and link are icons on the right, each with a
   name that appears on hover and is read aloud. Approve, send and save are words.
5. **The most frequent things are the closest.** Reviews that wait are the first page. `Ctrl K` opens
   the search from everywhere. `Ctrl F` stays with the browser, which finds something on the page. Tables are
   dense, numbers are aligned to the right.
6. **Every page has the same anatomy**, so people find things without looking for them.
7. **Only what takes text looks like a field.** *Search* in the navigation opens a window, so it is an entry
   like the others.

All colours and sizes are in `src/styles/tokens.css`, each colour in one version for light and one for
dark. The page follows the setting of the system. Every component has its own CSS module beside it.
Nobody writes a colour anywhere else.

**Narrow windows.** From 60rem on the navigation stands on the left, below that it is a menu. Tables
that do not fit become a list of blocks, or can be scrolled sideways if comparing rows matters, as in
the parts list.

**Accessibility** is part of the work, not a later step. Everything works with the keyboard. After a
change of the page the focus is on its title. Dialogs keep the focus and give it back. The tests check
every page with axe, and whether the focus is visible.

## Delivery

`npm run build` writes to `frontend/dist`. Django serves `index.html` for every address of the app,
`panel.html` for the page in KiCad, and the other files under `/static/app/`. Their names contain a
checksum, so browsers keep them for good, while `index.html` is asked for every time. If somebody has a page
open while a new version is installed, a script of the old version can be gone. The app then loads the page
again by itself.

The content security policy allows only scripts and styles from PartStudio itself. A library that adds
its own style element to the page does not work here.

In development `npm run dev` serves both on port 5173 with every change visible at once, and passes
requests for the backend on to Django on port 8000.
