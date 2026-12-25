from decimal import Decimal

import pytest

from partstudio.core.errors import Conflict, Denied, Invalid, Outdated
from partstudio.domain.parts.revisions import stop_using
from partstudio.domain.products.models import Lifecycle, Tag
from partstudio.domain.products.pcbs import PcbDetails, create_pcb
from partstudio.domain.products.pictures import remove_picture, set_picture
from partstudio.domain.products.products import (
    ProductDetails,
    add_part,
    add_pcb,
    change_quantity,
    create_product,
    remove_use,
    update_product,
)
from partstudio.domain.products.queries import events_of_product, find_products
from partstudio.domain.products.usage import boards_of, product_needs, where_used
from partstudio.platform.reviews.steps import discard
from tests import world
from tests.platform.test_pictures import drawing


@pytest.fixture
def drive(ada):
    return create_product(ada, ProductDetails("X-HV-20", tags=("HV", " 20  A", "hv")))


def last_event(product):
    return events_of_product(product).latest("at")


# --- Products and tags -----------------------------------------------------


def test_tags_are_reused_whatever_their_case(ada, drive):
    assert sorted(tag.name for tag in drive.tags.all()) == ["20 A", "HV"]
    other = create_product(ada, ProductDetails("X-HV-40", tags=("hv", "40 A")))
    assert Tag.objects.count() == 3
    update_product(ada, other, 1, ProductDetails("X-HV-40", tags=("hv",)), reason="Wrong")
    assert Tag.objects.count() == 2  # nobody uses 40 A any more


def test_names_are_unique(ada, drive):
    with pytest.raises(Invalid, match="already a product"):
        create_product(ada, ProductDetails("x-hv-20"))


def test_changes_are_in_the_history(ada, drive):
    new = ProductDetails("X-HV-20", tags=("HV",))
    with pytest.raises(Invalid, match="why"):
        update_product(ada, drive, 1, new, reason=" ")
    update_product(ada, drive, 1, new, reason="Wrong range")
    event = last_event(drive)
    assert (event.before, event.after) == ({"tags": ["20 A", "HV"]}, {"tags": ["HV"]})
    assert event.reason == "Wrong range"
    with pytest.raises(Outdated):
        update_product(ada, drive, 1, new, reason="x")


def test_products_are_found_by_text_lifecycle_and_all_tags(ada, drive):
    create_product(ada, ProductDetails("X-MV-20", tags=("MV", "20 A")))
    gone = ProductDetails("Y-HV-20", Lifecycle.DISCONTINUED, ("HV", "20 A", "Servo Y"))
    create_product(ada, gone)

    def found(**wanted):
        return [product.name for product in find_products(**wanted)]

    assert found() == ["X-HV-20", "X-MV-20", "Y-HV-20"]
    assert found(tags=["HV", "20 A"]) == ["X-HV-20", "Y-HV-20"]
    assert found(tags=["hv", "Servo Y"]) == ["Y-HV-20"]
    assert found(query="mv") == ["X-MV-20"]
    assert found(query="servo") == ["Y-HV-20"]  # a tag
    assert found(lifecycle="current") == ["X-HV-20", "X-MV-20"]
    assert found(lifecycle="discontinued") == ["Y-HV-20"]


# --- PCBs and parts of a product -------------------------------------------


def test_a_pcb_is_shared_by_products(ada, ben, drive):
    a = world.released_board(ada, ben, "Control", "A", {"1102-001": 2})
    other = create_product(ada, ProductDetails("Y"))
    use = add_pcb(ada, drive, a.pcb, quantity=2)
    add_pcb(ada, other, a.pcb)
    b = world.released_board(ada, ben, a.pcb, "B", {"1102-001": 3})
    assert [board.revision for board in (*boards_of(drive), *boards_of(other))] == [b, b]
    with pytest.raises(Conflict, match="already uses"):
        add_pcb(ada, drive, a.pcb)
    with pytest.raises(Conflict, match="no revision"):
        add_pcb(ada, drive, create_pcb(ada, PcbDetails("Empty")))
    with pytest.raises(Invalid, match="whole number"):
        change_quantity(ada, use, Decimal("1.5"), reason="New layout")
    change_quantity(ada, use, Decimal(1), reason="New layout")
    event = last_event(drive)
    assert event.before == {"pcb": "Control", "quantity": "2"}
    assert event.after == {"pcb": "Control", "quantity": "1"} and event.reason == "New layout"
    remove_use(ada, use, reason="Not needed")
    assert not drive.pcbs.exists() and other.pcbs.count() == 1


def test_parts_without_a_pcb(ada, ben, viewer, resistors, drive, part):
    revision = world.released_board(ada, ben, "Control", "A", {part.kpn: 1})
    add_pcb(ada, drive, revision.pcb, quantity=2)
    with pytest.raises(Invalid, match="There is no part 9"):
        add_part(ada, drive, "9")
    with pytest.raises(Invalid, match="above 0"):
        add_part(ada, drive, part.kpn, quantity=Decimal(0))
    with pytest.raises(Denied):
        add_part(viewer, drive, part.kpn)
    use = add_part(ada, drive, f" {part.kpn} ", quantity=Decimal("1.5"))
    with pytest.raises(Conflict, match="already contains"):
        add_part(ada, drive, part.kpn)

    (need,) = product_needs(drive)
    assert (need.kpn, need.quantity) == (part.kpn, Decimal("3.5"))  # 2 on PCBs
    change_quantity(ada, use, Decimal(2), reason="Two sides")
    event = last_event(drive)
    assert event.after == {"part": part.kpn, "quantity": "2"} and event.before["quantity"] == "1.5"
    remove_use(ada, use, reason="Not needed")
    assert not drive.parts.exists()

    weak = world.approved_part(ada, ben, resistors, "Weak")
    stop_using(ada, weak, reason="Too weak")
    with pytest.raises(Conflict, match="Do not use"):
        add_part(ada, drive, weak.kpn)


# --- Where used ------------------------------------------------------------


def test_where_used_reads_every_bom(ada, ben, drive):
    a = world.released_board(ada, ben, "Control", "A", {"1102-001": 2, "1102-002": 1})
    world.released_board(ada, ben, a.pcb, "B", {"1102-001": 3})
    draft = world.new_board(ada, a.pcb, "C", {"1102-001": 4})
    power = world.released_board(ada, ben, "Power", "A", {"1102-001": 5, "1102-0011": 9})
    add_pcb(ada, drive, power.pcb, quantity=2)

    def used(kpn, *, replaced=False):
        return [
            (row.revision.pcb.name, row.revision.name, row.quantity)
            for row in where_used(kpn).on_pcbs
            if row.replaced is replaced
        ]

    assert used("1102-001") == [("Control", "C", 4), ("Control", "B", 3), ("Power", "A", 5)]
    assert used("1102-001", replaced=True) == [("Control", "A", 2)]
    assert used("1102-002") == []
    row = next(row for row in where_used("1102-001").on_pcbs if row.revision == power)
    assert [(use.product, use.quantity) for use in row.products] == [(drive, 10)]
    # A product has the PCB in every current revision, and never in a replaced one.
    add_pcb(ada, drive, a.pcb)
    amounts = {
        row.revision.name: [(use.product, use.quantity) for use in row.products]
        for row in where_used("1102-001").on_pcbs[:2]
    }
    assert amounts == {"C": [(drive, 4)], "B": [(drive, 3)]}
    assert [row.products for row in where_used("1102-002").on_pcbs] == [[]]
    discard(ada, draft, draft.version, text="Wrong")
    assert used("1102-001") == [("Control", "B", 3), ("Power", "A", 5)]


def test_what_is_no_longer_current_can_be_left_out(ada, ben, part, drive):
    kpn = part.kpn
    shared, old, free = (
        world.released_board(ada, ben, name, "A", {kpn: 1}) for name in ("Shared", "Old", "Free")
    )
    newer = world.released_board(ada, ben, shared.pcb, "B", {kpn: 2})
    gone = create_product(ada, ProductDetails("Z-OLD", Lifecycle.DISCONTINUED))
    for product, revision in ((drive, shared), (gone, shared), (gone, old)):
        add_pcb(ada, product, revision.pcb)
    add_part(ada, gone, kpn)

    def rows(**wanted):
        found = where_used(kpn, **wanted)
        assert (found.replaced, found.discontinued) == (1, 1)  # so nobody misses what is hidden
        assert [use.product for use in found.directly] == (
            [gone] if wanted.get("discontinued", True) else []
        )
        return [(row.revision, [use.product for use in row.products]) for row in found.on_pcbs]

    everything = [(free, []), (old, [gone]), (newer, [drive, gone]), (shared, [])]
    assert rows() == everything
    assert rows(replaced=False) == everything[:3]
    assert rows(discontinued=False) == [(free, []), (newer, [drive]), (shared, [])]
    assert rows(replaced=False, discontinued=False) == [(free, []), (newer, [drive])]


# --- Pictures --------------------------------------------------------------


def test_pictures_of_products_and_pcbs(ada, ben, drive):
    pcb = create_pcb(ada, PcbDetails("Control"))
    for item in (drive, pcb):
        with pytest.raises(Denied):
            set_picture(ben, item, drawing())
        first = set_picture(ada, item, drawing()).picture
        second = set_picture(ada, item, drawing()).picture
        assert first.pk != second.pk  # so browsers can keep what they have loaded
        assert remove_picture(ada, item).picture is None
        remove_picture(ada, item)  # nothing happens
    actions = events_of_product(drive).order_by("at").values_list("action", flat=True)
    assert list(actions) == [
        *("product.created", "product.picture_set", "product.picture_set"),
        "product.picture_removed",
    ]
