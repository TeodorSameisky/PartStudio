"""One tool for a name of which nobody knows what it stands for."""

from pydantic import Field

from partstudio.insights.search import search
from partstudio.interfaces import links
from partstudio.interfaces.mcp.facts import address
from partstudio.interfaces.mcp.registry import Arguments, Facts, Text, tool
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

VIEWS = (Privilege.PART_VIEW, Privilege.PRODUCT_VIEW)


class SearchEverything(Arguments):
    query: Text = Field(min_length=1, description="A number, a name, or a part of one.")


@tool("Search everything", either=VIEWS)
def search_everything(user: User, wanted: SearchEverything) -> Facts:
    """Find out what a number or name stands for: an internal part (parts), a manufacturer part
    (mpns), a symbol or footprint (library), a product or a PCB. At most 10 of each area.

    The tools for each area can do more, such as filters by values, status or category.
    """
    return {
        "areas": [
            {
                "area": hits.area,
                "total": hits.total,
                "rows": [
                    {
                        "name": hit.name,
                        "about": hit.about,
                        "exact": hit.exact,
                        "page": address(links.AREAS[hits.area](hit.key)),
                    }
                    for hit in hits.items
                ],
            }
            for hits in search(user, wanted.query, most=10)
        ]
    }
