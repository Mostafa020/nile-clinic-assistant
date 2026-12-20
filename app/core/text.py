import re
import unicodedata

_ARABIC = re.compile(r"[\u0600-\u06FF]")
_ARABIC_WORD = re.compile(r"[\u0600-\u06FF]+")
_PRESENTATION_FORMS = re.compile(r"[\uFB50-\uFEFF]")


def is_arabic(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    return sum(1 for c in letters if _ARABIC.match(c)) / len(letters) > 0.4


def clean_text(text: str) -> str:
    """Consistent text without changing what it says.

    NFKC turns Arabic presentation forms back into normal letters. We do NOT strip
    diacritics or unify alef forms: that is a search decision.
    """
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def looks_broken_arabic(text: str) -> bool:
    """If many 'Arabic words' are one single letter, the PDF text came out broken."""
    words = _ARABIC_WORD.findall(text)
    if len(words) < 10:
        return False
    return sum(1 for w in words if len(w) == 1) / len(words) > 0.3
