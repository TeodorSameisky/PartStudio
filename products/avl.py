"""The enhanced BOM: the KPNs from the EDA tool with the MPNs approved for them now."""

from collections import Counter, defaultdict

from parts.search import find_parts
from sources.models import ApprovedSource, Status


def with_approved_mpns(lines):
    """Gives every line its part, a description, its approved `uses`, and a `problem` with
    its `level` for the status dot, if there is one.

    MPNs that can still be bought come first; otherwise the order says nothing.
    """
    lines = list(lines)
    parts = {p.kpn: p for p in find_parts().filter(kpn__in={line.kpn for line in lines})}
    uses = defaultdict(list)
    for use in ApprovedSource.objects.filter(
        part__in=[part.pk for part in parts.values()], state=ApprovedSource.State.APPROVED
    ).select_related("manufacturer_part__manufacturer"):
        uses[use.part_id].append(use)
    for line in lines:
        line.part = parts.get(line.kpn)
        line.text = line.part.shown_description if line.part else line.description
        line.uses = sorted(
            uses[line.part.pk] if line.part else [],
            key=lambda use: use.manufacturer_part.status == Status.OBSOLETE,
        )
        line.problem, line.level = _problem(line)
    return lines


def count_problems(lines):
    """(problem, number of lines) of lines from above, the most frequent first."""
    return Counter(line.problem for line in lines if line.problem).most_common()


def _problem(line):
    if line.part is None:
        return ("Unknown number" if line.kpn else "No part number"), "bad"
    if line.part.do_not_use:
        return "Do not use", "bad"
    if line.part.current_id is None:
        return "Not approved", "bad"
    if not line.uses:
        return "No approved MPN", "bad"
    if all(use.manufacturer_part.status == Status.OBSOLETE for use in line.uses):
        return "Every MPN is obsolete", "bad"
    return "", "good"
