"""Turning a Markdown answer into what a chat app can show."""

import re

_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table_to_lines(rows: list[str]) -> list[str]:
    header, *body = [_cells(row) for row in rows]
    lines = []
    for row in body:
        pairs = [
            f"{name}: {value}" if name else value
            for name, value in zip(header[1:], row[1:], strict=False) if value
        ]
        lines.append(f"• {row[0]}" + (f" ({'; '.join(pairs)})" if pairs else ""))
    return lines


def to_plain(text: str) -> str:
    """Markdown removed: tables become one bullet per row, links "name (url)"."""
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        if "|" in lines[i] and i + 1 < len(lines) and _TABLE_RULE.match(lines[i + 1]):
            end = i + 2
            while end < len(lines) and "|" in lines[end]:
                end += 1
            out += _table_to_lines([lines[i], *lines[i + 2:end]])
            i = end
            continue
        out.append(lines[i])
        i += 1
    text = "\n".join(out)
    text = re.sub(r"!?\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", text)
    text = re.sub(r"^\s*(?:```.*|[-*_]{3,})\s*$", "", text, flags=re.M)
    text = re.sub(r"^#{1,6}\s+|^>\s?", "", text, flags=re.M)
    text = re.sub(r"^(\s*)[-*+]\s+", r"\1• ", text, flags=re.M)
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])", r"\1", text)
    text = re.sub(r"(?<!\w)_(?=\S)([^_\n]+?)(?<=\S)_(?!\w)", r"\1", text)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_text(text: str, limit: int) -> list[str]:
    """`text` in parts of at most `limit` characters, cut at the largest break
    that fits: a blank line, a line end, a sentence end, a space."""
    parts = []
    while len(text) > limit:
        cut = 0
        for mark in ("\n\n", "\n", ". ", " "):
            # Up to len(mark) past the limit: the break itself is trimmed away.
            found = text.rfind(mark, 0, limit + (0 if mark == ". " else len(mark)))
            if found >= limit // 3:
                cut = found + (1 if mark == ". " else 0)
                break
        cut = cut or limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [part for part in (*parts, text) if part]
