from __future__ import annotations

import re
from dataclasses import dataclass

# Latin abbreviations that commonly end with a period and should not split.
_ABBREV = {
    "e.g",
    "i.e",
    "vs",
    "etc",
    "dr",
    "mr",
    "mrs",
    "ms",
    "prof",
    "jr",
    "sr",
    "st",
    "no",
    "vol",
    "fig",
    "eq",
    "approx",
    "dept",
    "univ",
}

_URL_RE = re.compile(r"(?i)\bhttps?://|www\.")
_VERSIONISH = re.compile(r"(?i)\bv?\d+(?:\.\d+){1,3}\b")
_FILE_EXT = re.compile(
    r"(?i)\b[\w.-]+\.(?:py|js|ts|tsx|jsx|json|md|txt|csv|pdf|docx?|xlsx?|pptx?|html?|css|yml|yaml|xml|sql|sh|bat|ps1)\b"
)


@dataclass(frozen=True)
class Sentence:
    text: str
    start: int
    end: int


class SentenceSplitter:
    """Chinese/English aware sentence splitter with span mapping."""

    def __init__(self, *, keep_newlines_as_boundary: bool = True) -> None:
        self.keep_newlines_as_boundary = keep_newlines_as_boundary

    def split(self, text: str) -> list[Sentence]:
        if not text or not text.strip():
            return []

        sentences: list[Sentence] = []
        start = 0
        i = 0
        n = len(text)

        while i < n:
            ch = text[i]

            if self.keep_newlines_as_boundary and ch == "\n":
                # Treat blank-line or single newline after content as soft boundary
                # only when the current buffer already has substance and next is not mid-word.
                piece = text[start:i]
                if piece.strip():
                    # Consume consecutive newlines into the sentence end position.
                    end = i
                    while end < n and text[end] == "\n":
                        end += 1
                    sentences.append(Sentence(text=piece, start=start, end=i))
                    start = end
                    i = end
                    continue

            if self._is_terminal(text, i):
                end = i + 1
                # Include trailing quotes/brackets commonly glued after CJK punctuation.
                while end < n and text[end] in "\"'”’」』）)】》>":
                    end += 1
                piece = text[start:end]
                if piece.strip():
                    sentences.append(Sentence(text=piece, start=start, end=end))
                # Skip spaces after English terminators.
                while end < n and text[end] in " \t":
                    end += 1
                start = end
                i = end
                continue

            i += 1

        if start < n:
            piece = text[start:]
            if piece.strip():
                sentences.append(Sentence(text=piece, start=start, end=n))
            elif sentences:
                # Extend last span to cover trailing whitespace only when needed for mapping.
                last = sentences[-1]
                sentences[-1] = Sentence(text=last.text, start=last.start, end=n)

        return sentences

    def _is_terminal(self, text: str, index: int) -> bool:
        ch = text[index]
        if ch in "。？！；":
            return True
        if ch not in ".?!":
            return False

        # Decimal: 3.14
        if ch == "." and index > 0 and index + 1 < len(text):
            if text[index - 1].isdigit() and text[index + 1].isdigit():
                return False

        left = text[max(0, index - 40) : index + 1]
        right = text[index : min(len(text), index + 40)]

        # URL / filename / version around the period.
        window = text[max(0, index - 60) : min(len(text), index + 40)]
        if _URL_RE.search(window):
            # Only suppress when the period is inside the URL token.
            for match in re.finditer(r"(?i)\b(?:https?://|www\.)[^\s]+", window):
                abs_start = max(0, index - 60) + match.start()
                abs_end = max(0, index - 60) + match.end()
                if abs_start <= index < abs_end:
                    return False
        for match in _FILE_EXT.finditer(window):
            abs_start = max(0, index - 60) + match.start()
            abs_end = max(0, index - 60) + match.end()
            if abs_start <= index < abs_end:
                return False
        for match in _VERSIONISH.finditer(window):
            abs_start = max(0, index - 60) + match.start()
            abs_end = max(0, index - 60) + match.end()
            if abs_start <= index < abs_end:
                return False

        # Abbreviation: look at token before the period.
        if ch == ".":
            m = re.search(r"([A-Za-z]+)\.$", left)
            if m and m.group(1).lower() in _ABBREV:
                return False
            # Single capital initials: "U.S." / "A."
            if re.search(r"\b[A-Z]\.$", left):
                return False

        # Require a plausible sentence start after English terminator (space or CJK / EOS).
        if index + 1 >= len(text):
            return True
        nxt = text[index + 1]
        if nxt in " \t\n\"'“‘（([【《":
            return True
        # CJK after English punctuation without space.
        if "\u4e00" <= nxt <= "\u9fff":
            return True
        # No space and lowercase latin → likely abbreviation / domain.
        if nxt.islower() or nxt.isdigit():
            return False
        return nxt.isupper()
