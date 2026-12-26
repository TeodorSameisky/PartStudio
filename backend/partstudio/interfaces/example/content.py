"""What the example contains. Everything is made with the same rules that people work with."""

import io
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from django.utils import timezone
from PIL import Image, ImageDraw

from partstudio.domain.cad.models import LibraryItem
from partstudio.domain.cad.revisions import new_version, upload_for_part
from partstudio.domain.manufacturers.models import ManufacturerPart, MpnStatus
from partstudio.domain.manufacturers.mpns import MpnDetails, create_mpn, set_status
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.categories import create_category
from partstudio.domain.parts.models import Category, Organisation, Part, PartRevision
from partstudio.domain.parts.numbering import reserve_numbers, save_organisation
from partstudio.domain.parts.parameters import save_parameter
from partstudio.domain.parts.revisions import (
    PartContent,
    PartIdentity,
    change_part,
    create_existing_part,
    create_part,
    stop_using,
)
from partstudio.domain.pricing.models import ExchangeRate
from partstudio.domain.pricing.offers import OfferDetails, add_offer, import_price_list
from partstudio.domain.pricing.purchases import PurchaseDetails, add_purchase
from partstudio.domain.products import pictures
from partstudio.domain.products.models import Pcb, PcbFileKind, PcbRevision
from partstudio.domain.products.pcbs import (
    PcbDetails,
    RevisionDetails,
    add_file,
    create_pcb,
    download_bom,
    start_revision,
    upload_bom,
)
from partstudio.domain.products.products import ProductDetails, add_part, add_pcb, create_product
from partstudio.interfaces.example import cad
from partstudio.platform.connections.rules import POSSIBLE, set_allowed
from partstudio.platform.identity.models import Role, RoleAssignment, RoleSource, User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.identity.roles import save_role
from partstudio.platform.reviews import steps
from partstudio.platform.reviews.models import Reviewable

type Prices = Sequence[tuple[int, str]]

PEOPLE = {
    "ada": ("Ada", "Lindqvist", ("Engineer",)),
    "ben": ("Ben", "Okafor", ("Approver", "Engineer")),
    "chris": ("Chris", "Moreau", ("Librarian", "Engineer")),
    "dana": ("Dana", "Weiss", ("Viewer",)),
}


def _file(text: str) -> io.BytesIO:
    return io.BytesIO(text.encode())


def _board_picture(size: tuple[int, int], colour: str) -> io.BytesIO:
    """A simple drawing of a board, so that lists do not look empty."""
    width, height = size
    image = Image.new("RGB", size, colour)
    draw = ImageDraw.Draw(image)
    for x in (30, width - 30):
        for y in (30, height - 30):
            draw.ellipse((x - 12, y - 12, x + 12, y + 12), fill="#d9d9d9")
    draw.rectangle((width * 0.3, height * 0.3, width * 0.55, height * 0.62), fill="#1c1c1c")
    draw.rectangle((width * 0.68, height * 0.25, width * 0.82, height * 0.72), fill="#e8e4d8")
    for column in range(7):
        left = width * (0.12 + column * 0.03)
        draw.rectangle((left, height * 0.75, left + width * 0.015, height * 0.82), fill="#c9a227")
    return _png(image)


def _drift_plot() -> io.BytesIO:
    """A measurement, as somebody would paste it into a comment."""
    image = Image.new("RGB", (900, 520), "white")
    draw = ImageDraw.Draw(image)
    for row in range(5):
        y = 50 + row * 100
        draw.line((130, y, 860, y), fill="#d9d9d9", width=2)
        draw.text((115, y), f"{40 - row * 20} ppm", "#444444", anchor="rm", font_size=20)
    for column in range(7):
        label = f"{column * 25 - 25} °C"
        draw.text((160 + column * 110, 470), label, "#444444", anchor="mt", font_size=20)
    # The curve touches zero at 25 °C, as a shunt made of an alloy does.
    curve = [(160 + step * 6.6, 250 + ((step - 33) / 7.2) ** 2) for step in range(101)]
    draw.line(curve, fill="#1f5c3a", width=5, joint="curve")
    return _png(image)


def _png(image: Image.Image) -> io.BytesIO:
    out = io.BytesIO()
    image.save(out, "PNG")
    out.seek(0)
    return out


# Name in this file, description, package, manufacturers with their MPNs
CIRCUITS = (
    (
        "driver",
        "Isolated gate driver, 2 channels",
        "SOIC-16W",
        (("Texas Instruments", "UCC21520DW"), ("Infineon", "2EDF7275K")),
    ),
    (
        "mcu",
        "Microcontroller Cortex-M4, 512 KB",
        "LQFP-100",
        (("STMicroelectronics", "STM32F407VGT6"),),
    ),
    (
        "can",
        "CAN FD transceiver",
        "SOIC-8",
        (("Texas Instruments", "TCAN1042DR"), ("NXP", "TJA1044GT/3")),
    ),
    ("ldo", "LDO 3.3 V, 500 mA", "SOT-223", (("Diodes Incorporated", "AZ1117CH-3.3TRG1"),)),
    (
        "amplifier",
        "Isolated amplifier for current sensing",
        "SOIC-8W",
        (("Broadcom", "ACPL-C87A-500E"),),
    ),
)

OFFERS: tuple[tuple[str, str, str, Prices], ...] = (
    ("UCC21520DW", "Texas Instruments", "USD", ((1, "3.42"), (100, "2.31"), (1000, "1.78"))),
    ("STM32F407VGT6", "STMicroelectronics", "EUR", ((1, "11.9"), (90, "8.15"), (540, "7.4"))),
    ("TCAN1042DR", "Texas Instruments", "USD", ((1, "1.12"), (2500, "0.52"))),
    ("ACPL-C87A-500E", "Broadcom", "USD", ((1000, "3.9"),)),
    ("1935174", "Phoenix Contact", "EUR", ((1, "0.98"), (250, "0.61"))),
)

type Pieces = Mapping[str, int]  # name of the part in this file to pieces on the board


class Example:
    def __init__(self, admin: User, password: str | None) -> None:
        self.admin = admin
        self.people = {name: self._person(name, password) for name in PEOPLE}
        self.ada, self.ben = self.people["ada"], self.people["ben"]
        self.chris = self.people["chris"]
        self.today = timezone.localdate()

    def _person(self, name: str, password: str | None) -> User:
        first, last, roles = PEOPLE[name]
        user = User.objects.create_user(
            name, f"{name}@example.com", password, first_name=first, last_name=last
        )
        for role in Role.objects.filter(name__in=roles):
            RoleAssignment.objects.create(user=user, role=role, source=RoleSource.MANUAL)
        return user

    def make(self) -> None:
        self._library()
        self._boards()
        self._products()
        self._prices()
        self._open_work()
        # Who tries PartStudio may want to see what an AI client can prepare.
        set_allowed(self.admin, [choice.privilege for choice in POSSIBLE])

    # --- Short ways ---------------------------------------------------------

    def _approve[T: Reviewable](self, author: User, item: T) -> T:
        item.refresh_from_db()
        if item.state == "draft":
            item = steps.submit(author, item, item.version)
        return steps.approve(self.ben if author != self.ben else self.chris, item, item.version)

    def _part(
        self,
        category: Category,
        text: str,
        values: Mapping[UUID, str],
        mpns: Sequence[str],
        files: cad.Files = (),
    ) -> Part:
        content = PartContent(text, values=values)
        return self._use(create_part(self.ada, self.power, category, content), mpns, files)

    def _use(self, part: Part, mpns: Sequence[str], files: cad.Files) -> Part:
        """Approved, together with these MPNs and CAD data."""
        for mpn in mpns:
            propose_mpn(self.ada, part, self.mpns[mpn])
        if files:
            upload_for_part(self.ada, part, None, files)
        self._approve(self.ada, part.shown)
        part.refresh_from_db()
        return part

    def _mpn(self, maker: str, mpn: str, text: str, status: str = "active") -> None:
        rohs = "unknown" if status == "unknown" else "compliant"
        details = MpnDetails(maker, mpn, text, rohs=rohs)
        item = create_mpn(self.chris, details, confirmed=True)
        if status != "unknown":
            last_buy = self.today + timedelta(days=120) if status == "last_buy" else None
            item = set_status(
                self.chris,
                item,
                status=MpnStatus(status),
                source="Manufacturer website",
                last_buy_date=last_buy,
            )
        self.mpns[mpn] = self._approve(self.chris, item)

    # --- Categories, MPNs and parts -----------------------------------------

    def _library(self) -> None:
        self.mpns: dict[str, ManufacturerPart] = {}
        self.parts: dict[str, Part] = {}
        main = Organisation.objects.get()
        self.power = save_organisation(self.admin, main, name="Example Power", pattern=main.pattern)
        self._passives()
        self._semiconductors()
        self._connectors()
        self._old_numbers()

    def _passives(self) -> None:
        resistors = create_category(
            self.admin, code="1102", name="Resistors", description="Fixed resistors, SMD and THT"
        )
        ohms = save_parameter(
            self.admin, resistors, name="Resistance", kind="number", unit="Ω", required=True
        )
        size = save_parameter(
            self.admin,
            resistors,
            name="Package",
            kind="choice",
            choices=("0402", "0603", "0805", "2512"),
            required=True,
        )
        tolerance = save_parameter(self.admin, resistors, name="Tolerance", kind="number", unit="%")
        for value in "10 47 100 330 1k 2k2 4k7 10k 22k 47k 100k 1M".split():
            code = value.upper() if value[-1] in "kM" else f"{value}R"
            mpns = [f"CRCW0603{code}FKEA", f"RC0603FR-07{code}L"]
            self._mpn("Vishay", mpns[0], f"Thick film resistor {value}, 1%")
            self._mpn("Yageo", mpns[1], f"Resistor {value} 1% 0603")
            values = {ohms.pk: value, size.pk: "0603", tolerance.pk: "1"}
            self.parts[f"R {value}"] = self._part(
                resistors, f"Resistor {value} 1% 0603", values, mpns, cad.resistor("0603")
            )
        self._mpn("Bourns", "CRA2512-FZ-R010ELF", "Current sense resistor 10 mΩ", "nrnd")
        self.parts["R shunt"] = self._part(
            resistors,
            "Shunt 10m 1% 2512",
            {ohms.pk: "0.01", size.pk: "2512", tolerance.pk: "1"},
            ["CRA2512-FZ-R010ELF"],
            cad.resistor("2512"),
        )
        reserve_numbers(
            self.admin, self.power, resistors, first=900, last=949, reason="Previous library"
        )
        old = create_existing_part(
            self.admin,
            PartIdentity(self.power, resistors, "1102-900"),
            PartContent("Resistor 10k 5% 0805", values={ohms.pk: "10k", size.pk: "0805"}),
        )
        self._approve(self.admin, old.shown)
        old.refresh_from_db()
        stop_using(
            self.ben,
            old,
            reason="The 1% version costs the same.",
            replaced_by=self.parts["R 10k"].kpn,
        )

        capacitors = create_category(
            self.admin, code="1201", name="Capacitors", description="Ceramic and electrolytic"
        )
        farads = save_parameter(
            self.admin, capacitors, name="Capacitance", kind="number", unit="F", required=True
        )
        volts = save_parameter(
            self.admin, capacitors, name="Voltage", kind="number", unit="V", required=True
        )
        kind = save_parameter(
            self.admin, capacitors, name="Dielectric", kind="choice", choices=("C0G", "X5R", "X7R")
        )
        for value, voltage, dielectric, mpn in (
            ("100p", "50", "C0G", "GRM1885C1H101JA01D"),
            ("1n", "50", "X7R", "GRM188R71H102KA01D"),
            ("100n", "50", "X7R", "GCJ188R71H104KA12D"),
            ("1u", "25", "X7R", "GRM188R71E105KA12D"),
            ("10u", "25", "X5R", "GRM21BR61E106KA73L"),
        ):
            status = "last_buy" if value == "1u" else "active"
            self._mpn("Murata", mpn, f"MLCC {value}F {voltage}V {dielectric}", status)
            self.parts[f"C {value}"] = self._part(
                capacitors,
                f"Capacitor {value}F {voltage}V {dielectric}",
                {farads.pk: value, volts.pk: voltage, kind.pk: dielectric},
                [mpn],
                cad.capacitor("0805" if value == "10u" else "0603"),
            )
        self.resistors, self.resistance, self.package = resistors, ohms.pk, size.pk
        self.capacitors, self.capacitance, self.voltage = capacitors, farads.pk, volts.pk

    def _semiconductors(self) -> None:
        circuits = create_category(self.admin, code="2101", name="Integrated circuits")
        package = save_parameter(self.admin, circuits, name="Package", kind="text")
        status = {"ACPL-C87A-500E": "obsolete", "AZ1117CH-3.3TRG1": "unknown"}
        for key, text, case, sources in CIRCUITS:
            for maker, mpn in sources:
                self._mpn(maker, mpn, text, status.get(mpn, "active"))
            mpns = [mpn for _, mpn in sources]
            # Nobody has drawn the microcontroller yet.
            files = cad.circuit(key) if key in cad.CIRCUITS else ()
            self.parts[key] = self._part(circuits, text, {package.pk: case}, mpns, files)

    def _connectors(self) -> None:
        connectors = create_category(self.admin, code="1301", name="Connectors")
        poles = save_parameter(self.admin, connectors, name="Poles", kind="number", required=True)
        for key, text, number, maker, mpn, draw in (
            ("header", "Pin header 2.54 mm", "6", "Würth Elektronik", "61300611121", cad.header),
            ("terminal", "Terminal block 5.08 mm", "3", "Phoenix Contact", "1935174", cad.terminal),
        ):
            self._mpn(maker, mpn, text)
            self.parts[key] = self._part(
                connectors, f"{text}, {number} poles", {poles.pk: number}, [mpn], draw()
            )

    def _old_numbers(self) -> None:
        """A company that joined later. Its part numbers follow no rule."""
        self.sensors = save_organisation(self.admin, name="Example Sensors", takes_existing=True)
        self._mpn("Vishay", "CRCW060349K9FKEA", "Thick film resistor 49k9, 1%")
        self._mpn("Murata", "GRM21BR71E105KA99L", "MLCC 1uF 25V X7R")
        for key, kpn, category, text, values, mpn, files in (
            (
                *("old R 49k9", "R0603-49K9-1", self.resistors, "Resistor 49k9 1% 0603"),
                {self.resistance: "49k9", self.package: "0603"},
                *("CRCW060349K9FKEA", cad.resistor("0603")),
            ),
            (
                *("old C 1u", "C0805-1U/25", self.capacitors, "Capacitor 1uF 25V X7R 0805"),
                {self.capacitance: "1u", self.voltage: "25"},
                *("GRM21BR71E105KA99L", cad.capacitor("0805")),
            ),
        ):
            identity = PartIdentity(self.sensors, category, kpn)
            part = create_existing_part(self.ada, identity, PartContent(text, values=values))
            self.parts[key] = self._use(part, [mpn], files)

    # --- Boards ---------------------------------------------------------------

    def _bom(self, pieces: Pieces) -> str:
        """A list as an EDA tool writes it."""
        lines = ["KPN,Quantity,References,Fitted"]
        used = Counter[str]()
        for key, quantity in pieces.items():
            letter = {"R ": "R", "C ": "C", "he": "X", "te": "X"}.get(
                key.removeprefix("old ")[:2], "U"
            )
            names = " ".join(f"{letter}{used[letter] + n + 1}" for n in range(quantity))
            used[letter] += quantity
            kpn = self.parts[key].kpn if key in self.parts else key
            lines.append(f"{kpn},{quantity},{names},yes")
        lines.append(",1,TP1,no")
        return "\n".join(lines)

    def _revision(self, pcb: Pcb, name: str, pieces: Pieces, notes: str) -> PcbRevision:
        details = RevisionDetails(name, notes=notes, repository_ref=f"rev-{name.lower()}")
        revision = start_revision(self.ada, pcb, details)
        file_name = f"{pcb.name.lower().replace(' ', '-')}-{name}.csv"
        return upload_bom(self.ada, revision, revision.version, file_name, _file(self._bom(pieces)))

    def _files(self, revision: PcbRevision, name: str) -> None:
        for kind, file in (
            (PcbFileKind.FABRICATION, f"gate-driver-{name}.zip"),
            (PcbFileKind.PLACEMENT, f"gate-driver-{name}-pnp.csv"),
        ):
            add_file(self.ada, revision, kind, file, _file(f"{kind} {name}"))

    def _boards(self) -> None:
        address = "https://git.example.com/hardware/"
        self.driver = create_pcb(
            self.ada,
            PcbDetails("Gate driver", "Drives two half bridges, isolated", f"{address}gate-driver"),
        )
        pictures.set_picture(self.ada, self.driver, _board_picture((480, 320), "#1f5c3a"))
        pieces = {
            "driver": 2,
            "amplifier": 2,
            "R 10k": 4,
            "R 10": 8,
            "C 100n": 12,
            "C 1u": 4,
            "header": 1,
        }
        first = self._revision(self.driver, "A", pieces, "First series.")
        self._files(first, "A")
        self._approve(self.ada, first)
        stronger = {**pieces, "R 10": 12, "C 10u": 2}
        second = self._revision(self.driver, "B", stronger, "Stronger gate drive, more filtering.")
        self._files(second, "B")
        self.driver_b = self._approve(self.ada, second)
        download_bom(self.ada, self.driver_b)

        self.control = create_pcb(
            self.ada,
            PcbDetails("Control board", "Controller, CAN and analog inputs", f"{address}control"),
        )
        pictures.set_picture(self.ada, self.control, _board_picture((420, 420), "#1d3f72"))
        self.control_pieces = {
            "mcu": 1,
            "can": 2,
            "ldo": 1,
            "R 100": 6,
            "R 4k7": 10,
            "R 10k": 14,
            "C 100p": 8,
            "C 100n": 30,
            "C 10u": 6,
            "terminal": 4,
        }
        released = self._revision(self.control, "A", self.control_pieces, "First series.")
        self._approve(self.ada, released)

        self.sensor = create_pcb(
            self.ada, PcbDetails("Sensor board", "Measures currents up to 100 A")
        )
        pieces = {"amplifier": 1, "old R 49k9": 2, "old C 1u": 3, "R 100": 2, "header": 1}
        self._approve(self.ada, self._revision(self.sensor, "3", pieces, "Taken over as it is."))

    def _products(self) -> None:
        drive = create_product(
            self.ada,
            ProductDetails(
                "MV 10", "active", ("Drives", "Medium voltage"), "Medium-voltage drive, 10 MW"
            ),
        )
        pictures.set_picture(self.ada, drive, _board_picture((480, 360), "#5a5a5a"))
        add_pcb(self.ada, drive, self.driver, quantity=6)
        add_pcb(self.ada, drive, self.control, quantity=1)
        add_part(self.ada, drive, self.parts["terminal"].kpn, quantity=Decimal(2))
        small = create_product(
            self.ada, ProductDetails("LV 2", "development", ("Drives",), "Low-voltage drive, 2 kW")
        )
        add_pcb(self.ada, small, self.control, quantity=1)
        old = create_product(
            self.ada, ProductDetails("Test bench 1", "discontinued", ("Test",), "Load for drives")
        )
        add_pcb(self.ada, old, self.driver, quantity=2)
        sensor = create_product(
            self.ada, ProductDetails("CS 100", "active", ("Sensors",), "Current sensor, 100 A")
        )
        add_pcb(self.ada, sensor, self.sensor, quantity=1)

    # --- Prices ---------------------------------------------------------------

    def _offer(self, mpn: str, supplier: str, currency: str, prices: Prices) -> None:
        offered = self.today - timedelta(days=20)
        details = OfferDetails(
            supplier,
            currency,
            reference=f"Q-{mpn[:5]}",
            offered_on=offered,
            valid_until=offered + timedelta(days=90),
        )
        add_offer(self.ada, self.mpns[mpn], details, prices=prices)

    def _prices(self) -> None:
        role = save_role(
            self.admin,
            name="Purchasing",
            description="Sees and enters prices",
            privileges=[Privilege.COST_VIEW, Privilege.COST_EDIT],
        )
        for person in (self.ada, self.ben):
            RoleAssignment.objects.create(user=person, role=role, source=RoleSource.MANUAL)
        ExchangeRate.objects.create(currency="USD", rate=Decimal("1.0834"), published_on=self.today)
        for mpn, supplier, currency, prices in OFFERS:
            self._offer(mpn, supplier, currency, prices)
        rows = ["KPN,Quantity,Price"]
        for key, part in self.parts.items():
            if key[:2] in ("R ", "C ") and key != "R shunt":
                rows.append(f"{part.kpn},1,{'0.0042' if key[0] == 'R' else '0.013'}")
        rows.append("9999-001,1,0.5")
        import_price_list(
            self.ada,
            OfferDetails(
                "Example EMS", "EUR", "ems", "PL 2026-11", self.today - timedelta(days=40)
            ),
            name="price-list-2026-11.csv",
            upload=_file("\n".join(rows)),
        )
        add_purchase(
            self.ada,
            self.driver_b,
            PurchaseDetails(
                "Example EMS",
                200,
                Decimal("38.90"),
                "EUR",
                "PO 4711",
                self.today - timedelta(days=30),
            ),
        )

    # --- What people still work on ----------------------------------------------

    def _change(self, part: Part, reason: str, **content: str) -> PartRevision:
        shown = part.shown
        text = {"description": shown.description, "notes": shown.notes, **content}
        values = {one.parameter_id: one.text for one in shown.values.all()}
        new = PartContent(**text, values=values)
        return change_part(self.ada, part, shown.pk, shown.version, new, reason=reason)

    def _open_work(self) -> None:
        # Waits for Ben: a changed part, an MPN, a board and a footprint.
        revision = self._change(
            self.parts["R shunt"],
            "The layout needs the values for pulses.",
            notes="Pulse load 60 W for 5 ms. See the datasheet, figure 4.",
        )
        steps.submit(self.ada, revision, revision.version, to=self.ben)

        spare = create_mpn(
            self.ada,
            MpnDetails(
                "Vishay",
                "WSL2512R0100FEA",
                "Current sense resistor 10 mΩ",
                datasheet_url="https://example.com/wsl.pdf",
                rohs="compliant",
            ),
            confirmed=True,
        )
        steps.submit(
            self.ada, spare, spare.version, to=self.ben, text="Second source for the shunt."
        )
        measured = steps.read_images([_drift_plot()])
        steps.comment(self.chris, spare, "We have measured it: the drift is fine.", measured)

        more = {**self.control_pieces, "R 330": 4, "2101-999": 1}
        third = self._revision(self.control, "B", more, "Status LEDs and a second supervisor.")
        steps.submit(self.ada, third, third.version, to=self.ben)

        # Chris has a better footprint, which is valid for all parts that use it.
        used = LibraryItem.objects.get(name="SOIC-8")
        reason = "Longer pads, so that the solder joints can be inspected."
        _, _, model = cad.circuit("can")
        _, footprint, _ = cad.circuit("can", longer=0.4)
        longer = new_version(self.chris, used, reason, [footprint, model])
        steps.submit(self.chris, longer, longer.version, to=self.ben)

        # Ada's own drafts: a returned part with its CAD data, and a new MPN.
        part = create_part(
            self.ada,
            self.power,
            self.resistors,
            PartContent("Resistor 5k6 0402", values={self.resistance: "5k6", self.package: "0402"}),
        )
        upload_for_part(self.ada, part, None, cad.resistor("0402"))
        waiting = steps.submit(self.ada, part.shown, part.shown.version)
        steps.send_back(self.ben, waiting, waiting.version, text="Do we need the 0402 size?")
        new = MpnDetails("Panasonic", "ERJ-2RKF5601X", "Resistor 5k6 1% 0402")
        create_mpn(self.ada, new, confirmed=True)
