"""Which figures of a card have no external source (E03-REQ-05).

A figure is a number outside headings, dates, links and code. It has a source if its
paragraph or list item carries an `http` or `https` link. In doubt it is marked.
"""

import re
from typing import Final

# A backtick later on the same line makes it inline code, not a fence.
_FENCE: Final = re.compile(r"\s*(`{3,}(?=[^`]*$)|~{3,})")
_HEADING: Final = re.compile(r" {0,3}#{1,6}(\s|$)")
_ITEM: Final = re.compile(r"\s*([-*+]|\d{1,9}[.)])\s+")
_ROW: Final = re.compile(r"\s*\|")
_COMMENT: Final = re.compile(r"<!--(?:(?!<!--).)*?-->", re.DOTALL)
_CODE: Final = re.compile(r"(?<!`)(`{1,3})(?!`)[^`]*\1")
_SOURCE: Final = re.compile(r"https?://[^\s)>\]]", re.IGNORECASE)
_MONTH: Final = (
    "(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre"
    "|noviembre|diciembre)"
)
# A date is not the start of a count either.
_NOT_A_COUNT: Final = r"(?![ \t]*(?:[%€$]|(?:euros?|dólares)\b))"
# What may follow a year. Any other word could be what the number counts.
_AFTER_YEAR: Final = (
    r"(?![ \t]*[%€$])(?=\s*(?:$|[.,;:!?)\]|\"»]"
    r"|(?:y|e|o|u|ni|a|al|con|de|del|en|el|la|lo|los|las|se|ya|no|que|por|para|su|sus|un|una"
    r"|es|fue|hay|son|será|sigue|pero|como|según|hasta|desde)\b"
    r"|[^\W\d]+(?:mos|ó|aron|ieron)\b))"
)
# Taken out before looking for numbers: link targets, links and dates.
_NOT_FIGURES: Final = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\]\([^)\s\]]{0,2000}(\s+\"[^\"]{0,300}\")?\)",
        r"https?://[^\s)>\]]+",
        r"\b(19|20)\d{2}-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?\b" + _NOT_A_COUNT,
        r"\b\d{1,2}/\d{1,2}/\d{2,4}\b",
        rf"(\b\d{{1,2}}\s+(de\s+)?)?\b{_MONTH}\b(\s+(de\s+|del\s+)?\d{{4}}\b{_AFTER_YEAR})?",
        r"\b(en|de|desde|del|año)\s+20[1-3]\d\b" + _AFTER_YEAR,
    )
)
# Digits glued to a word are part of its name, as in `v2`, `MP4` or `H264`.
_NUMBER: Final = re.compile(r"(?<![^\W_x])\d")


def unsourced_lines(body: str, first_line: int = 1) -> list[int]:
    """The line of each line of `body` that holds a figure without a source."""
    # Comments are not read by anyone; their line breaks keep the numbering.
    body = _COMMENT.sub(lambda found: "\n" * found[0].count("\n"), body)
    found: list[int] = []
    block: list[tuple[int, str]] = []
    fence = ""

    def close() -> None:
        if not any(_SOURCE.search(text) for _, text in block):
            found.extend(number for number, text in block if _has_figure(text))
        block.clear()

    for number, line in enumerate(body.split("\n"), first_line):
        mark = _FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence):
                fence = ""
            continue
        if mark:
            close()
            fence = mark[1]
            continue
        line = _CODE.sub(" ", line)
        if not line.strip() or _HEADING.match(line):
            close()
            continue
        if item := _ITEM.match(line):
            close()
            line = line[item.end() :]
        elif _ROW.match(line):
            close()
        block.append((number, line))
        if _ROW.match(line):
            close()
    close()
    return found


def has_unsourced_figure(text: str) -> bool:
    """`unsourced_lines` for a single line of plain text, such as a summary."""
    return not _SOURCE.search(text) and _has_figure(_CODE.sub(" ", text))


def _has_figure(line: str) -> bool:
    for pattern in _NOT_FIGURES:
        line = pattern.sub(" ", line)
    return _NUMBER.search(line) is not None
