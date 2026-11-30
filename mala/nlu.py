"""Understanding what callers say: digits, yes/no, numbers, IFSC codes,
language switches and profile facts. Rule-based so the prototype works
without any API key; llm.py adds an optional smarter layer on top."""

import re

from .i18n import LANG_WORDS, NO, YES

DIGIT_WORDS = {
    # English / Hinglish
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "shunya": "0", "ek": "1", "do": "2", "teen": "3", "char": "4", "chaar": "4", "paanch": "5",
    "panch": "5", "chhe": "6", "che": "6", "chheh": "6", "saat": "7", "aath": "8", "nau": "9",
    # Hindi
    "शून्य": "0", "ज़ीरो": "0", "जीरो": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
    "पांच": "5", "पाँच": "5", "छह": "6", "छः": "6", "छे": "6", "सात": "7", "आठ": "8", "नौ": "9",
    # Bengali
    "শূন্য": "0", "জিরো": "0", "এক": "1", "দুই": "2", "তিন": "3", "চার": "4", "পাঁচ": "5",
    "ছয়": "6", "ছয়": "6", "সাত": "7", "আট": "8", "নয়": "9", "নয়": "9",
    # Tamil
    "பூஜ்ஜியம்": "0", "ஜீரோ": "0", "ஒன்று": "1", "ஒண்ணு": "1", "இரண்டு": "2", "ரெண்டு": "2",
    "மூன்று": "3", "மூணு": "3", "நான்கு": "4", "நாலு": "4", "ஐந்து": "5", "அஞ்சு": "5",
    "ஆறு": "6", "ஏழு": "7", "எட்டு": "8", "ஒன்பது": "9",
}
NATIVE_DIGITS = str.maketrans("०१२३४५६७८९০১২৩৪৫৬৭৮৯௦௧௨௩௪௫௬௭௮௯", "0123456789" * 3)

STOP_WORDS = {"bas", "khatam", "done", "बस", "ख़त्म", "खत्म", "ব্যস", "শেষ", "போதும்", "முடிந்தது"}


def tokens(text: str) -> list[str]:
    text = (text or "").lower().translate(NATIVE_DIGITS)
    return [w for w in re.split(r"[\s,.!?।॥\-:;'\"]+", text) if w]


def extract_digits(text: str) -> str:
    """'2 1 4 7', '2147', 'do ek char saat', 'दो एक चार सात' -> '2147'."""
    out = []
    for w in tokens(text):
        if w.isdigit():
            out.append(w)
        elif w in DIGIT_WORDS:
            out.append(DIGIT_WORDS[w])
    return "".join(out)


def yes_no(text: str | None, digits: str | None = None) -> bool | None:
    if digits:
        return {"1": True, "2": False}.get(digits[:1])
    words = set(tokens(text or ""))
    if words & NO:
        return False
    if words & YES:
        return True
    return None


def said_stop(text: str | None, digits: str | None = None) -> bool:
    return (digits or "").endswith("#") or bool(set(tokens(text or "")) & STOP_WORDS)


def detect_language_switch(text: str | None) -> str | None:
    words = set(tokens(text or ""))
    for lang, names in LANG_WORDS.items():
        if words & {n.lower() for n in names}:
            return lang
    return None


def script_language(text: str | None) -> str | None:
    """Which Indian script dominates the transcript, if any."""
    counts = {"hi": 0, "bn": 0, "ta": 0}
    for ch in text or "":
        o = ord(ch)
        if 0x0900 <= o <= 0x097F:
            counts["hi"] += 1
        elif 0x0980 <= o <= 0x09FF:
            counts["bn"] += 1
        elif 0x0B80 <= o <= 0x0BFF:
            counts["ta"] += 1
    lang, n = max(counts.items(), key=lambda kv: kv[1])
    return lang if n >= 3 else None


FRACTIONS = {"dhai": 2.5, "ढाई": 2.5, "dedh": 1.5, "डेढ़": 1.5, "डेढ": 1.5, "sava": 1.25, "सवा": 1.25,
             "আড়াই": 2.5, "দেড়": 1.5}
NUMBER_WORDS = {**{k: int(v) for k, v in DIGIT_WORDS.items() if v != "0"},
                "das": 10, "दस": 10, "দশ": 10, "பத்து": 10, "ten": 10,
                "bees": 20, "बीस": 20, "twenty": 20, "tees": 30, "तीस": 30, "thirty": 30,
                "chalis": 40, "चालीस": 40, "forty": 40, "pachas": 50, "पचास": 50, "fifty": 50,
                "saath": 60, "साठ": 60, "sixty": 60, "sattar": 70, "सत्तर": 70, "seventy": 70,
                "assi": 80, "अस्सी": 80, "eighty": 80}


def extract_number(text: str | None) -> float | None:
    t = (text or "").lower().translate(NATIVE_DIGITS)
    m = re.search(r"\d+(?:\.\d+)?", t)
    if m:
        return float(m.group())
    for w in tokens(t):
        if w in FRACTIONS:
            return FRACTIONS[w]
    for w in tokens(t):
        if w in NUMBER_WORDS:
            return float(NUMBER_WORDS[w])
    return None


LETTER_WORDS = {
    "a": "A", "ay": "A", "ए": "A", "bee": "B", "b": "B", "बी": "B", "see": "C", "c": "C", "सी": "C",
    "d": "D", "dee": "D", "डी": "D", "e": "E", "ई": "E", "f": "F", "ef": "F", "एफ": "F", "एफ़": "F",
    "g": "G", "gee": "G", "जी": "G", "h": "H", "aitch": "H", "एच": "H", "i": "I", "eye": "I", "आई": "I",
    "j": "J", "jay": "J", "जे": "J", "k": "K", "kay": "K", "के": "K", "l": "L", "el": "L", "एल": "L",
    "m": "M", "em": "M", "एम": "M", "n": "N", "en": "N", "एन": "N", "o": "O", "ओ": "O",
    "p": "P", "pee": "P", "पी": "P", "q": "Q", "queue": "Q", "क्यू": "Q", "r": "R", "are": "R", "आर": "R",
    "s": "S", "es": "S", "एस": "S", "t": "T", "tee": "T", "टी": "T", "u": "U", "you": "U", "यू": "U",
    "v": "V", "vee": "V", "वी": "V", "w": "W", "डब्ल्यू": "W", "x": "X", "ex": "X", "एक्स": "X",
    "y": "Y", "why": "Y", "वाई": "Y", "z": "Z", "zed": "Z", "जेड": "Z",
    "এস": "S", "বি": "B", "আই": "I", "এন": "N", "এইচ": "H", "ডি": "D", "সি": "C", "এ": "A", "ইউ": "U", "কে": "K",
    "எஸ்": "S", "பி": "B", "ஐ": "I", "என்": "N", "ஹெச்": "H", "டி": "D", "சி": "C", "ஏ": "A", "யூ": "U", "கே": "K",
}
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def extract_ifsc(text: str | None) -> str:
    """'S B I N zero zero one two three four five' -> 'SBIN0012345'."""
    raw = (text or "").translate(NATIVE_DIGITS)
    compact = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if IFSC_RE.match(compact):
        return compact
    out = []
    for w in tokens(raw):
        if w in DIGIT_WORDS:
            out.append(DIGIT_WORDS[w])
        elif w in LETTER_WORDS:
            out.append(LETTER_WORDS[w])
        elif re.fullmatch(r"[a-z0-9]+", w):
            out.append(w.upper())
    return "".join(out)


def valid_ifsc(code: str) -> bool:
    return bool(IFSC_RE.match(code or ""))


FARMER = {"kisan", "farmer", "kheti", "kisani", "kheti-baadi", "farming", "किसान", "खेती", "किसानी",
          "কৃষক", "চাষি", "চাষ", "চাষী", "விவசாயி", "விவசாயம்"}
WIDOW = {"widow", "vidhwa", "vidhva", "विधवा", "বিধবা", "விதவை"}
ACRE = {"acre", "acres", "एकड़", "एकड", "एकर", "একর", "ஏக்கர்"}
GAS = {"gas", "lpg", "cylinder", "गैस", "सिलेंडर", "গ্যাস", "সিলিন্ডার", "கேஸ்", "சிலிண்டர்", "எரிவாயு"}


def extract_profile(text: str | None) -> dict:
    """Pull whatever profile facts a free answer contains."""
    words = tokens(text or "")
    ws = set(words)
    found: dict = {}
    if ws & FARMER:
        found["is_farmer"] = True
    if ws & WIDOW:
        found["widow_in_family"] = True
    if ws & ACRE:
        for i, w in enumerate(words):
            if w in ACRE and i > 0:
                n = extract_number(" ".join(words[max(0, i - 2):i]))
                if n is not None:
                    found["land_acres"] = n
                    found.setdefault("is_farmer", True)
                break
    if ws & GAS:
        found["has_lpg"] = not bool(ws & NO)
    return found
