"""Reads language, delivery day, slot and STOP from the customer's own words."""

import re
import unicodedata
from datetime import date

# Leaves out words that are also English, such as "do" and "main".
HINGLISH_WORDS = set(
    "hai hain haan han nahi nahin mera meri mujhe mein kya kal parso aaj ko ka ki "
    "ke aap tum log bhejo bhej aao aa jao karo kar toh lunga lungi chahiye theek thik sahi galat "
    "ghar pe tha thi gaya bhaiya bhai kab kaun kyun mat wapas paisa paise".split()
)

# Longer phrases come first, because "day after tomorrow" contains "tomorrow".
DAY_PHRASES = [
    (2, ("day after tomorrow", "நாளை மறுநாள்", "நாளை மறுநாளைக்கு")),
    (2, ("parso", "parson", "परसों", "परसो", "நாளன்னைக்கு")),
    (1, ("tomorrow", "kal", "कल", "நாளை", "நாளைக்கு")),
    (0, ("today", "aaj", "आज", "இன்று", "இன்னைக்கு")),
]

SLOT_WORDS = {
    "morning": ("morning", "subah", "subha", "सुबह", "காலை", "காலையில்"),
    "afternoon": (
        "afternoon", "dopahar", "dopehar", "dupahar", "दोपहर", "மதியம்", "பிற்பகல்",
    ),
    "evening": ("evening", "shaam", "sham", "शाम", "மாலை", "மாலையில்"),
}

# Monday first, as in date.weekday().
WEEKDAY_WORDS = [
    ("monday", "somvar", "somwar", "सोमवार", "திங்கள்"),
    ("tuesday", "mangalvar", "mangalwar", "मंगलवार", "செவ்வாய்"),
    ("wednesday", "budhvar", "budhwar", "बुधवार", "புதன்"),
    ("thursday", "guruvar", "guruwar", "गुरुवार", "வியாழன்"),
    ("friday", "shukravar", "shukrawar", "शुक्रवार", "வெள்ளி"),
    ("saturday", "shanivar", "shaniwar", "शनिवार", "சனி"),
    ("sunday", "ravivar", "raviwar", "itvar", "रविवार", "ஞாயிறு"),
]

NEGATIVE_WORDS = {"no", "nope", "nahi", "nahin", "नहीं", "नही", "இல்லை", "வேண்டாம்"}

# A message is a plain "yes" only if every word is in this set.
AFFIRMATIVE_WORDS = set(
    "yes yeah yep ok okay correct right confirm confirmed sure please it is that s "
    "haan han haa ha ji sahi hai theek thik bilkul "
    "हाँ हां हा जी सही है ठीक बिल्कुल ஆம் ஆமாம் சரி சரிதான்".split()
)
# Words that agree by themselves, unlike "it is" or "hai".
AGREEING_WORDS = AFFIRMATIVE_WORDS - set("please it is that s hai है".split())

# Matched against the whole message, so "stop wasting my time" is not an opt-out.
STOP_MESSAGES = {
    "stop",
    "stop stop",
    "please stop",
    "stop please",
    "unsubscribe",
    "opt out",
    "स्टॉप",
    "ஸ்டாப்",
}
# Matched anywhere in the message, as these can only mean "stop messaging me".
STOP_PHRASES = (
    "stop messag",
    "stop sending",
    "stop texting",
    "stop contacting",
    "do not message",
    "don t message",
    "dont message",
    "bhejna band kar",
    "message band kar",
    "messages band kar",
    "message mat bhej",
    "message mat kar",
    "भेजना बंद कर",
    "मैसेज बंद कर",
    "संदेश बंद कर",
    "मैसेज मत",
    "संदेश मत",
    "செய்தி அனுப்ப வேண்டாம்",
    "செய்தி அனுப்பாதீர்கள்",
    "மெசேஜ் அனுப்ப வேண்டாம்",
    "மெசேஜ் அனுப்பாதீர்கள்",
)


def normalise(text: str) -> str:
    """Lowercase and replace punctuation with spaces, keeping Indic vowel signs."""
    text = unicodedata.normalize("NFC", text).casefold()
    kept = (c if unicodedata.category(c)[0] in "LMN" else " " for c in text)
    return " ".join("".join(kept).split())


def is_stop(text: str) -> bool:
    text = normalise(text)
    return text in STOP_MESSAGES or any(phrase in text for phrase in STOP_PHRASES)


def is_affirmative(text: str) -> bool:
    words = set(normalise(text).split())
    return words <= AFFIRMATIVE_WORDS and bool(words & AGREEING_WORDS)


def is_negative(text: str) -> bool:
    return normalise(text).split(" ")[0] in NEGATIVE_WORDS


def detect_language(text: str, current: str | None) -> str | None:
    """Return en, hi, hinglish or ta. Keep the current one if the text is unclear."""
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    words = [word for word in normalise(text).split() if word.isalpha()]
    if HINGLISH_WORDS.intersection(words):
        return "hinglish"
    return "en" if len(words) > 1 else current


def find_day_offsets(text: str, today: date) -> set[int]:
    """Return days from today for each day named, without checking it is allowed."""
    remaining = f" {normalise(text)} "
    found = set()
    for offset, phrases in DAY_PHRASES:
        for phrase in phrases:
            if f" {phrase} " in remaining:
                found.add(offset)
                remaining = remaining.replace(f" {phrase} ", "  ")
    words = set(remaining.split())
    for weekday, names in enumerate(WEEKDAY_WORDS):
        if words.intersection(names):
            found.add((weekday - today.weekday()) % 7)
    return found


def find_slots(text: str) -> set[str]:
    words = set(normalise(text).split())
    return {slot for slot, names in SLOT_WORDS.items() if words.intersection(names)}


def find_pincode(text: str) -> str | None:
    """Return the only number in the text, if it has the length of a pincode."""
    numbers = re.findall(r"\d+", text)
    return ascii_digits(numbers[0]) if [len(n) for n in numbers] == [6] else None


def ascii_digits(text: str) -> str:
    """Keep only the digits, converting Hindi and Tamil ones to 0-9."""
    return "".join(str(unicodedata.decimal(c)) for c in text if c.isdecimal())
