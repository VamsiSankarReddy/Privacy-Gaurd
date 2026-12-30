from __future__ import annotations

import re
from typing import Any

from backend.detection.pipeline import Entity


class SpacyDetector:
    """Thin spaCy adapter that returns PrivacyGuard's normalized entity records."""

    LABEL_MAP = {
        "PERSON": "PERSON",
        "ORG": "ORG",
        "GPE": "LOCATION",
        "LOC": "LOCATION",
        "FAC": "LOCATION",
    }
    INDIAN_STATES_UTS = {
        "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa",
        "gujarat", "haryana", "himachal pradesh", "jharkhand", "karnataka", "kerala",
        "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland",
        "odisha", "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura",
        "uttar pradesh", "uttarakhand", "west bengal", "andaman and nicobar islands",
        "chandigarh", "dadra and nagar haveli and daman and diu", "delhi", "jammu and kashmir",
        "ladakh", "lakshadweep", "puducherry",
    }
    COUNTRIES = {
        "india", "united states", "united states of america", "united kingdom", "canada",
        "australia", "new zealand", "singapore", "china", "japan", "france", "germany",
        "italy", "spain", "brazil", "mexico", "south africa", "united arab emirates",
        "sri lanka", "nepal", "bangladesh", "pakistan", "ireland", "netherlands",
    }
    INDIAN_CITIES = {"hyderabad", "bengaluru", "bangalore", "chennai"}
    DATE_SHAPE = re.compile(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})\b")
    GENERIC_HEADING = re.compile(
        r"^(?:(?:student|project|academic|personal|course|examination|exam|semester|subject|"
        r"result|scorecard|institution|contact|additional|identification)\s+){1,4}"
        r"(?:information|details|record|profile|summary|data)$",
        re.IGNORECASE,
    )
    QUALIFICATION = re.compile(
        r"^(?:bachelor|master|doctor(?:ate)?|associate)(?:\s+of|\s+in)\s+.+$|"
        r"^(?:b\.?\s?tech|m\.?\s?tech|b\.?\s?sc|m\.?\s?sc|b\.?\s?e|m\.?\s?e)$",
        re.IGNORECASE,
    )
    ACADEMIC_DISCIPLINE = re.compile(
        r"^(?:computer science|information technology|electronics(?: and communication)?|"
        r"electrical(?: and electronics)?|mechanical|civil|chemical|aerospace|biomedical|"
        r"automobile|mechatronics)\s+(?:and\s+\w+\s+)?engineering$|"
        r"^(?:computer science|information technology|electronics|mechanical|civil)\s+and\s+"
        r"(?:engineering|technology)$",
        re.IGNORECASE,
    )

    def __init__(self, nlp: Any) -> None:
        self._nlp = nlp

    def detect(self, text: str) -> list[Entity]:
        document = self._nlp(text)
        results: list[Entity] = []
        spans = list(document.ents)
        consumed: set[int] = set()
        for index, span in enumerate(spans):
            if index in consumed:
                continue
            start_char, end_char = span.start_char, span.end_char
            while start_char < end_char and text[start_char].isspace():
                start_char += 1
            while end_char > start_char and text[end_char - 1].isspace():
                end_char -= 1
            # spaCy may extend a heading/name span over the line break into the
            # next label or word in extracted academic text. Keep this entity on
            # its source line so later fields are not swallowed or masked.
            line_break = text.find("\n", start_char, end_char)
            if line_break >= 0:
                end_char = line_break
            if span.label_ not in self.LABEL_MAP or start_char >= end_char:
                continue
            value = text[start_char:end_char]
            normalized = " ".join(value.casefold().split())
            if self.DATE_SHAPE.search(value):
                continue
            if text[end_char:end_char + 4].lstrip().startswith((":", "：", "#")):
                continue
            if self.GENERIC_HEADING.fullmatch(value) or self.QUALIFICATION.fullmatch(value):
                continue
            category = self.LABEL_MAP[span.label_]
            line_start = text.rfind("\n", 0, start_char) + 1
            line_end = text.find("\n", end_char)
            if line_end < 0:
                line_end = len(text)
            is_standalone = not text[line_start:start_char].strip() and not text[end_char:line_end].strip()
            if category == "ORG" and is_standalone and (
                self.GENERIC_HEADING.fullmatch(value)
                or self.ACADEMIC_DISCIPLINE.fullmatch(value)
            ):
                continue
            if re.fullmatch(r"(?i)(?:\.?(?:txt|csv|pdf|docx))", value.strip()):
                continue

            if normalized in self.INDIAN_STATES_UTS | self.COUNTRIES:
                category = "LOCATION"
            # Small English models occasionally label an Indian given name as LOC.
            # When it is immediately followed by a PERSON span, normalize the pair.
            if category == "LOCATION" and index + 1 < len(spans):
                following = spans[index + 1]
                between = text[span.end_char:following.start_char]
                following_is_name_candidate = (following.label_ == "PERSON" or
                                                following.label_ in {"GPE", "LOC", "NORP"} and len(following) == 1)
                if (following_is_name_candidate and re.fullmatch(r"\s+", between)
                        and value.istitle() and following.text.istitle()
                        and normalized not in self.INDIAN_STATES_UTS | self.COUNTRIES
                        and " ".join(f"{normalized} {following.text.casefold()}".split())
                        not in self.INDIAN_STATES_UTS | self.COUNTRIES):
                    results.append(Entity("PERSON", start_char, following.end_char,
                                          "nlp", methods=("nlp",),
                                          original_label=f"{span.label_}+{following.label_}"))
                    # Consume the following span so it does not also appear as LOCATION.
                    consumed.add(index + 1)
                    continue
            results.append(Entity(category, start_char, end_char, "nlp",
                                  methods=("nlp",), original_label=span.label_))

        # Supplement the small English model with a short India-location lexicon
        # for common cities it sometimes misses. Person-span suppression happens
        # later in the shared pipeline, so this cannot override a recognized name.
        for city in self.INDIAN_CITIES:
            for match in re.finditer(rf"(?i)(?<!\w){re.escape(city)}(?!\w)", text):
                if not any(entity.start < match.end() and match.start() < entity.end
                           for entity in results):
                    results.append(Entity("LOCATION", match.start(), match.end(), "nlp",
                                          methods=("nlp",), original_label="GAZETTEER"))
        return results


def load_spacy_detector(model_name: str = "en_core_web_sm") -> SpacyDetector | None:
    """Load the CPU-capable small model; return None when package/model is unavailable."""
    try:
        import spacy

        return SpacyDetector(spacy.load(model_name))
    except (ImportError, OSError):
        return None
