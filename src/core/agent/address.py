"""Reads address details in code, so that the model never has to see them."""

import re

from src.core.agent.language import ascii_digits

# Five and seven digits are caught too, so that we can say the pincode is wrong.
PINCODE = re.compile(r"(?<!\d)(?:\d{3}\s\d{3}|\d{5,7})(?!\d)")
PINCODE_LABEL = re.compile(
    r"(?:pin\s*code|pin|पिन\s*कोड|पिन|பின்\s*கோடு|பின்)\W*(?:is|hai|है)?\W*$", re.I
)
HOUSE = re.compile(
    r"(?<!\w)(?:"
    r"(?:flat|house|plot|door|room|shop|h\.?\s?no|makaan|makan|ghar|"
    r"फ्लैट|मकान|प्लॉट|घर|வீட்டு|வீடு|பிளாட்|கதவு)"
    r"\s*(?:no\b\.?|number|नंबर|नं\.?|எண்)?[\s:.#-]*[A-Za-z]?-?\d"
    r"|[A-Za-z]{1,2}-?\d)",
    re.I,
)
BARE_NUMBER = re.compile(r"(?<![\w-])\d")
SENTENCE_END = re.compile(r"\n|[.।!?](?=\s|$)")
LANDMARKS = (
    re.compile(
        r"(?:land\s*mark|लैंडमार्क|லேண்ட்மார்க்|அடையாளம்)\s*(?:is|hai|है)?[\s:-]*"
        r"(?P<name>[^,.।\n]+)",
        re.I,
    ),
    re.compile(r"\b(?:near|opposite|opp\.?|behind|beside|next to)\s+(?P<name>[^,.।\n]+)", re.I),
    re.compile(
        r"(?P<name>[^,.।\n]+?)\s+(?:ke\s+(?:paas|pass|samne|peeche)\b|"
        r"के\s+(?:पास|सामने|पीछे)|அருகில்|எதிரில்)",
        re.I,
    ),
)
EDGES = " \t\n,.;:-।"


def read_address(text: str, awaiting: str | None = None) -> dict[str, str]:
    """Return the line1, landmark and pincode found in a message, if any.

    `awaiting` is the detail we last asked for. A short answer may be just that.
    """
    found = {}
    # From here on, a line break marks where a detail was taken out.
    text = text.replace("\n", ", ").replace("[phone number]", "\n")
    rest = text
    pincodes = list(PINCODE.finditer(text))
    if pincodes:
        match = pincodes[-1]
        found["pincode"] = ascii_digits(match.group())
        before = PINCODE_LABEL.sub("", text[: match.start()])
        rest = f"{before}\n{text[match.end():]}"

    for pattern in LANDMARKS:
        match = pattern.search(rest)
        if match and match["name"].strip(EDGES):
            found["landmark"] = match["name"].strip(EDGES)
            rest = f"{rest[: match.start()]}\n{rest[match.end():]}"
            break

    house = HOUSE.search(rest)
    if house is None and (found or awaiting == "line1"):
        house = BARE_NUMBER.search(rest)
    if house:
        line1 = SENTENCE_END.split(rest[house.start() :], maxsplit=1)[0]
        if line1.strip(EDGES):
            found["line1"] = line1.strip(EDGES)

    if awaiting == "landmark" and not found and "?" not in text:
        found["landmark"] = text.strip(EDGES)
    return {name: value for name, value in found.items() if value}


def is_address(details: dict[str, str], *, collecting: bool) -> bool:
    """Tell whether the details are enough to treat the message as an address.

    One loose match, such as "near my office", counts only while we are collecting.
    """
    if collecting:
        return bool(details)
    return "line1" in details or len(details.get("pincode", "")) == 6


def mask_address(text: str) -> str:
    details = read_address(text)
    if is_address(details, collecting=False):
        for value in sorted(details.values(), key=len, reverse=True):
            text = re.sub(re.escape(value), "[address]", text, flags=re.I)
    return PINCODE.sub("[pincode]", text)
