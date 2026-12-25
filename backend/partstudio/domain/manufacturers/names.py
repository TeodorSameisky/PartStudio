"""Compare manufacturer names, so one company is not stored under several spellings."""

import re
import unicodedata
from difflib import SequenceMatcher

# Company forms say nothing about which company it is. They are only ignored at the end.
FORMS = frozenset(
    "ab ag as bv co company corp corporation gmbh inc incorporated kg kk limited llc ltd ltda "
    "nv oy plc pte pty sa sarl se spa srl".split()
)


def _words(name: str) -> list[str]:
    name = name.casefold().replace("ß", "ss").replace("ø", "o").replace("æ", "ae")
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    # S.p.A. and Co.,Ltd. become spa and co ltd.
    plain = re.sub(r"\b(\w)\.(?=\w\b)", r"\1", plain)
    words = re.findall(r"[^\W_]+", plain)
    short = list(words)
    while short and short[-1] in FORMS:
        short.pop()
    return short or words


def maker_key(name: str) -> str:
    """Equal for spellings that surely mean the same: Würth GmbH & Co. KG and WURTH."""
    return "".join(_words(name))


def looks_alike(one: str, other: str) -> bool:
    """Probably the same company, but a person has to decide."""
    first, second = _words(one), _words(other)
    a, b = "".join(first), "".join(second)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    if len(short) >= 4 and long.startswith(short):  # Vishay and Vishay Dale
        return True
    for key, words in ((a, second), (b, first)):  # TI and Texas Instruments
        if len(words) > 1 and key == "".join(word[0] for word in words):
            return True
    match = SequenceMatcher(None, a, b)
    return len(short) >= 5 and match.real_quick_ratio() > 0.84 and match.ratio() > 0.84
