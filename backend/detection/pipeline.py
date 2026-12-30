from __future__ import annotations

import re
from datetime import datetime
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Entity:
    entity_type: str
    start: int
    end: int
    source: str
    segments: tuple[tuple[int, int], ...] = ()
    methods: tuple[str, ...] = ()
    original_label: str | None = None

    def public(self, text: str) -> dict:
        data = asdict(self)
        data["segments"] = [list(segment) for segment in self.segments] or [[self.start, self.end]]
        data["methods"] = list(self.methods or (self.source,))
        data["entity_text"] = " ".join(text[start:end] for start, end in data["segments"])
        return data


PATTERNS = {
    "EMAIL": re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    # Candidate shape is intentionally broad; _valid_phone applies Indian/mobile checks.
    "PHONE": re.compile(r"(?<!\w)(?:\+?\d[\d ().-]{7,}\d)(?!\w)"),
}

LABELS: tuple[tuple[str, str], ...] = (
    (r"first\s+name", "PERSON"),
    (r"last\s+name", "PERSON"),
    (r"full\s+name", "PERSON"),
    (r"student\s+name", "PERSON"),
    (r"name", "PERSON"),
    (r"registration\s+(?:number|no\.?|#)", "STUDENT_ID"),
    (r"register\s+(?:number|no\.?|#)", "STUDENT_ID"),
    (r"student\s+id", "STUDENT_ID"),
    (r"email(?:\s+address)?", "EMAIL"),
    (r"phone(?:\s+number)?", "PHONE"),
    (r"mobile(?:\s+number)?", "PHONE"),
    (r"date\s+of\s+birth\s*\(\s*dob\s*\)", "DATE_OF_BIRTH"),
    (r"date\s+of\s+birth", "DATE_OF_BIRTH"),
    (r"birth\s+date", "DATE_OF_BIRTH"),
    (r"dob", "DATE_OF_BIRTH"),
    (r"address", "ADDRESS"),
)
LABEL_PATTERN = "(?:" + "|".join(label for label, _ in LABELS) + ")"
LABEL_VALUE = re.compile(
    rf"(?im)(?<!\w)(?P<label>{LABEL_PATTERN})\s*(?:[:：#-]\s*|\r?\n\s*)"
    rf"(?P<value>[^\r\n]*?)(?=\s{{2,}}(?={LABEL_PATTERN}\s*[:：#-])|$)"
)
LABEL_ONLY = re.compile(rf"(?i)^\s*(?P<label>{LABEL_PATTERN})\s*[:：#-]?\s*$")
LABEL_TYPES = {re.sub(r"\\s\+", " ", label).replace(r"\.?", ".").lower(): kind for label, kind in LABELS}


def _label_type(label: str) -> str:
    normalized = " ".join(label.lower().split()).rstrip(".")
    for pattern, kind in LABELS:
        if re.fullmatch(pattern, normalized, re.IGNORECASE):
            return kind
    return "PERSON"


def _valid_phone(value: str) -> bool:
    digits = "".join(character for character in value if character.isdigit())
    if digits.startswith("0091") and len(digits) == 14:
        return digits[4] in "6789"
    if value.lstrip().startswith("+") and digits.startswith("91") and len(digits) == 12:
        return digits[2] in "6789"
    if digits.startswith("91") and len(digits) == 12:
        return digits[2] in "6789"
    if digits.startswith("0") and len(digits) == 11:
        return digits[1] in "6789"
    if len(digits) == 10:
        return digits[0] in "6789"
    # Preserve international numbers in explicit +country-code form.
    return value.lstrip().startswith("+") and 11 <= len(digits) <= 15 and not digits.startswith("0")


def detect(text: str, nlp: object | None = None) -> list[Entity]:
    found: list[Entity] = []
    for kind, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            value = match.group().strip()
            start = match.start() + len(match.group()) - len(match.group().lstrip())
            if kind == "PHONE" and not _valid_phone(value):
                continue
            found.append(Entity(kind, start, start + len(value), "regex"))
    for match in LABEL_VALUE.finditer(text):
        label = match.group("label")
        value = match.group("value").strip()
        start, end = match.span("value")
        start += len(match.group("value")) - len(match.group("value").lstrip())
        end = start + len(value)
        kind = _label_type(label)
        if kind == "EMAIL":
            email = PATTERNS["EMAIL"].search(value)
            if not email:
                continue
            start += email.start()
            value = email.group()
            end = start + len(value)
        if kind == "STUDENT_ID" and not re.fullmatch(r"(?=[A-Za-z0-9/-]*\d)[A-Za-z0-9][A-Za-z0-9/-]{3,24}", value):
            continue
        if kind == "PHONE" and not _valid_phone(value):
            continue
        if kind == "DATE_OF_BIRTH" and not _valid_date(value):
            continue
        found.append(Entity(kind, start, end, "rule"))

    # A label isolated on its line may have its value on the next non-empty line.
    lines = list(re.finditer(r"[^\r\n]+", text))
    for index, line in enumerate(lines):
        label_match = LABEL_ONLY.fullmatch(line.group())
        if not label_match:
            continue
        next_index = index + 1
        while next_index < len(lines) and not lines[next_index].group().strip():
            next_index += 1
        if next_index == len(lines):
            continue
        value_match = lines[next_index]
        value = value_match.group().strip()
        start = value_match.start() + len(value_match.group()) - len(value_match.group().lstrip())
        if LABEL_ONLY.fullmatch(value_match.group()) or LABEL_VALUE.match(value):
            continue
        kind = _label_type(label_match.group("label"))
        if kind == "EMAIL":
            email = PATTERNS["EMAIL"].search(value)
            if not email:
                continue
            start += email.start()
            value = email.group()
        if kind == "STUDENT_ID" and not re.fullmatch(r"(?=[A-Za-z0-9/-]*\d)[A-Za-z0-9][A-Za-z0-9/-]{3,24}", value):
            continue
        if kind == "PHONE" and not _valid_phone(value):
            continue
        if kind == "DATE_OF_BIRTH" and not _valid_date(value):
            continue
        found.append(Entity(kind, start, start + len(value), "rule"))

    # Pair only adjacent First Name / Last Name fields, in either order, without
    # crossing another recognized label. Segments let masking retain field labels.
    first_names = [item for item in found if item.entity_type == "PERSON" and _preceding_label(text, item.start) == "first name"]
    last_names = [item for item in found if item.entity_type == "PERSON" and _preceding_label(text, item.start) == "last name"]
    paired: set[Entity] = set()
    for first in first_names:
        candidates = [last for last in last_names if last.start >= first.end and re.fullmatch(
            r"\s*last\s+name\s*[:：#-]?\s*", text[first.end:last.start], re.IGNORECASE)]
        if not candidates:
            continue
        last = min(candidates, key=lambda item: item.start)
        combined = Entity("PERSON", first.start, last.end, "rule", ((first.start, first.end), (last.start, last.end)))
        found.append(combined)
        paired.update((first, last))

    if nlp is not None:
        found.extend(nlp.detect(text))

    # If a valid PERSON span contains a partial PERSON span, keep the full span
    # and carry the inner detection methods forward. Distinct later occurrences
    # do not overlap and therefore remain independent.
    people = [item for item in found if item.entity_type == "PERSON"]
    contained_people: set[Entity] = set()
    for outer in people:
        inner_items = [inner for inner in people if inner != outer
                       and outer.start <= inner.start and inner.end <= outer.end
                       and (outer.start, outer.end) != (inner.start, inner.end)]
        if inner_items:
            methods = set(outer.methods or (outer.source,))
            for inner in inner_items:
                methods.update(inner.methods or (inner.source,))
                contained_people.add(inner)
            found[found.index(outer)] = Entity(
                outer.entity_type, outer.start, outer.end, outer.source,
                outer.segments, tuple(sorted(methods)), outer.original_label)
    found = [item for item in found if item not in contained_people]

    # PERSON classification outranks any overlapping LOCATION classification.
    # This is positional suppression only, not a value-based blacklist.
    people = [item for item in found if item.entity_type == "PERSON"]
    found = [item for item in found if item.entity_type != "LOCATION" or not any(
        item.start < person.end and person.start < item.end
        and (item.start, item.end) != (person.start, person.end) for person in people)]

    # Merge exact same-category spans and retain every contributing method.
    priority = {"rule": 0, "regex": 1, "nlp": 2}
    category_priority = {"PERSON": 0, "STUDENT_ID": 1, "EMAIL": 2, "PHONE": 3,
                         "DATE_OF_BIRTH": 4, "ADDRESS": 5, "ORG": 6, "LOCATION": 7}
    exact: dict[tuple, Entity] = {}
    for item in found:
        if item in paired:
            continue
        key = (item.start, item.end, item.segments)
        prior = exact.get(key)
        if prior is None:
            exact[key] = item
        else:
            methods = tuple(sorted(set(prior.methods or (prior.source,)) | set(item.methods or (item.source,))))
            preferred = min((prior, item), key=lambda entity: (
                priority.get(entity.source, 2), category_priority.get(entity.entity_type, 99)))
            exact[key] = Entity(preferred.entity_type, preferred.start, preferred.end,
                                preferred.source, preferred.segments, methods,
                                preferred.original_label or item.original_label)

    # For partial overlap retain existing rule > regex > NLP precedence.
    unique: list[Entity] = []
    for item in sorted(exact.values(), key=lambda e: (
            priority.get(e.source, 2), -(e.end-e.start),
            category_priority.get(e.entity_type, 99), e.start)):
        if not any(item.start < old.end and old.start < item.end for old in unique):
            unique.append(item)
    return sorted(unique, key=lambda e: e.start)


def _preceding_label(text: str, start: int) -> str | None:
    prefix = text[:start]
    match = re.search(rf"(?i)(?P<label>{LABEL_PATTERN})\s*[:：#-]?\s*$", prefix)
    return " ".join(match.group("label").lower().split()) if match else None


def _valid_date(value: str) -> bool:
    value = value.strip()
    for date_format in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            datetime.strptime(value, date_format)
            return True
        except ValueError:
            pass
    return False
