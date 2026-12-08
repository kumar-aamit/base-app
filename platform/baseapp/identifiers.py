"""Personal identifiers from the inputs that an answer repeats: values on labelled lines and IBAN-shaped tokens."""
import re

LABELS = [
    ("date of birth", re.compile(r"\b(date of birth|birth ?date|d\.?o\.?b\.?)\b", re.I)),
    ("national ID", re.compile(r"\b(national (id|identity|insurance)( number| no\.?)?|ssn|social security( number)?"
                               r"|ni (number|no\.?))\b", re.I)),
    ("IBAN", re.compile(r"\biban\b", re.I)),
    ("passport number", re.compile(r"\bpassport( number| no\.?)?\b", re.I)),
    ("account number", re.compile(r"\b(account|acct\.?) ?(number|no\.?|#)", re.I)),
]
LABELLED = re.compile(r"^\s*([^:=\n]{1,40}?)\s*[:=]\s*(.+?)\s*$", re.M)
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b")


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return []


def found(inputs: dict) -> list[tuple[str, str]]:
    """(label, value) for every identifier in the inputs; a value needs a digit and 5 characters."""
    pairs = []
    for text in strings(inputs):
        for line_label, value in LABELLED.findall(text):
            label = next((name for name, pattern in LABELS if pattern.search(line_label)), None)
            if label:
                pairs.append((label, value))
        pairs += [("IBAN", token) for token in IBAN.findall(text)]
    return [(label, value) for label, value in pairs
            if len(squash(value)) >= 5 and any(c.isdigit() for c in value)]


def repeated(inputs: dict, answer) -> list[str]:
    """The labels, never the values, of input identifiers the answer repeats, ignoring whitespace and case."""
    said = squash(" ".join(strings(answer)))
    labels = []
    for label, value in found(inputs):
        if squash(value) in said and label not in labels:
            labels.append(label)
    return labels
