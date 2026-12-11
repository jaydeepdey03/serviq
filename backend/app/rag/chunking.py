import re
from dataclasses import dataclass

_HEADING = re.compile(r"^#{1,6}\s+(.*)$")


@dataclass(frozen=True)
class TextChunk:
    ord: int
    text: str
    heading: str


def chunk_text(text: str, max_chars: int = 2000, overlap: int = 200) -> list[TextChunk]:
    """Heading-aware chunking: split on markdown headings, then pack paragraphs.

    Each chunk is prefixed with its heading so it is meaningful in isolation, and
    consecutive chunks inside one section share `overlap` characters of context.
    """
    if not 0 <= overlap < max_chars:
        raise ValueError("overlap must be >= 0 and < max_chars")
    chunks: list[TextChunk] = []
    for heading, body in _sections(text):
        for piece in _pack(body, max_chars, overlap):
            full = f"{heading}\n\n{piece}" if heading else piece
            chunks.append(TextChunk(ord=len(chunks), text=full.strip(), heading=heading))
    return chunks


def _sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading = ""
    buf: list[str] = []
    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            sections.append((heading, "\n".join(buf)))
            heading, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    sections.append((heading, "\n".join(buf)))
    return [(h, b) for h, b in sections if b.strip()]


def _pack(body: str, max_chars: int, overlap: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for para in (p.strip() for p in re.split(r"\n\s*\n", body)):
        if not para:
            continue
        if len(para) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.extend(_hard_split(para, max_chars, overlap))
        elif current and len(current) + 2 + len(para) > max_chars:
            pieces.append(current)
            tail = current[-overlap:] if overlap else ""
            current = para if len(tail) + 2 + len(para) > max_chars else f"{tail}\n\n{para}"
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        pieces.append(current)
    return pieces


def _hard_split(text: str, max_chars: int, overlap: int) -> list[str]:
    step = max_chars - overlap
    out = []
    for start in range(0, len(text), step):
        out.append(text[start : start + max_chars])
        if start + max_chars >= len(text):
            break
    return out
