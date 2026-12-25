"""Long lists come in pages."""

from collections.abc import Callable, Sequence
from typing import Any

from django.db.models import Model, QuerySet
from pydantic import BaseModel, Field


class PageQuery(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=200)


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int

    @classmethod
    def model_parametrized_name(cls, params: tuple[Any, ...]) -> str:
        """PartRow becomes PartRowPage."""
        return f"{params[0].__name__}Page"


def page_of[M, T](
    rows: Sequence[M], wanted: PageQuery, show: Callable[[list[M]], list[T]]
) -> Page[T]:
    """One page of a list. `show` gets all its rows at once, so it can load what they need."""
    return _page(rows, len(rows), wanted, show)


def page_of_rows[M: Model, T](
    rows: QuerySet[M], wanted: PageQuery, show: Callable[[list[M]], list[T]]
) -> Page[T]:
    """The same for a query, which only loads the rows of the page."""
    if not rows.ordered:  # also after annotate(Count(...)), which drops the order of the model
        raise ValueError(f"The list of {rows.model.__name__} needs an order to have pages")
    return _page(rows, rows.order_by().count(), wanted, show)


def _page[M, T](
    rows: Sequence[M] | QuerySet[M],  # type: ignore[type-var]
    total: int,
    wanted: PageQuery,
    show: Callable[[list[M]], list[T]],
) -> Page[T]:
    first = (wanted.page - 1) * wanted.page_size
    found = list(rows[first : first + wanted.page_size]) if first < total else []
    return Page(
        items=show(found) if found else [],
        total=total,
        page=wanted.page,
        page_size=wanted.page_size,
    )
