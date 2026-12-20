"""Cut text into chunks that carry where they came from.

One block per page or heading first, then each block is cut at the best separator.
Overlap keeps a sentence that crosses a cut whole in at least one chunk.
"""
import re
from dataclasses import dataclass

_SEPARATORS = ["\n\n", "\n", "۔ ", "؟ ", "? ", "! ", ". ", "، ", ", ", " "]


@dataclass
class Block:
    text: str
    page: int | None = None
    section: str | None = None


@dataclass
class ChunkData:
    text: str
    page: int | None
    section: str | None
    position: int


def split_text(text: str, size: int, overlap: int) -> list[str]:
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            cut = -1
            for sep in _SEPARATORS:
                idx = window.rfind(sep)
                if idx > size // 2:       # best separator in the second half of the window
                    cut = idx + len(sep)
                    break
            if cut > 0:
                end = start + cut
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def markdown_blocks(text: str) -> list[Block]:
    """One block per heading; each block starts with its heading, so the text alone says what it is about."""
    blocks: list[Block] = []
    title: str | None = None
    section: str | None = None
    buf: list[str] = []

    def flush():
        body = "\n".join(buf).strip()
        if body and any(not ln.startswith("#") for ln in body.splitlines() if ln.strip()):
            blocks.append(Block(body, None, section or title))
        buf.clear()

    for line in text.splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            flush()
            level, heading = len(m.group(1)), m.group(2).strip()
            if level == 1:
                title, section = heading, heading
            else:
                section = heading
            buf.append(line)
        else:
            buf.append(line)
    flush()
    return blocks


def chunk_blocks(blocks: list[Block], size: int, overlap: int) -> list[ChunkData]:
    out: list[ChunkData] = []
    for b in blocks:
        for piece in split_text(b.text, size, overlap):
            out.append(ChunkData(piece, b.page, b.section, len(out)))
    return out
