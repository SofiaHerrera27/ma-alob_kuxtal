"""Pure-Python PDF text extractor (with optional pypdf support) and clean PDF generator."""

from __future__ import annotations

import hashlib
import re
import zlib
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decode_pdf_literal(raw: bytes) -> str:
    """Decode a PDF literal string (...) handling escapes and octal codes."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 92 and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            if nxt == ord("n"):
                out.append(10)
                i += 2
            elif nxt == ord("r"):
                out.append(13)
                i += 2
            elif nxt == ord("t"):
                out.append(9)
                i += 2
            elif nxt == ord("b"):
                out.append(8)
                i += 2
            elif nxt == ord("f"):
                out.append(12)
                i += 2
            elif nxt in (ord("("), ord(")"), 92):
                out.append(nxt)
                i += 2
            elif 48 <= nxt <= 55:  # octal \ddd
                oct_digits = []
                j = i + 1
                while j < n and len(oct_digits) < 3 and 48 <= raw[j] <= 55:
                    oct_digits.append(chr(raw[j]))
                    j += 1
                out.append(int("".join(oct_digits), 8) & 0xFF)
                i = j
            elif nxt in (10, 13):  # line continuation
                i += 2
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1

    raw_bytes = bytes(out)
    if raw_bytes.startswith(b"\xfe\xff"):
        return raw_bytes[2:].decode("utf-16-be", errors="replace")
    return raw_bytes.decode("cp1252", errors="replace")


def _decode_pdf_hex(hex_bytes: bytes) -> str:
    cleaned = re.sub(rb"\s+", b"", hex_bytes)
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        raw = bytes.fromhex(cleaned.decode("ascii"))
    except ValueError:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    return raw.decode("cp1252", errors="replace")


def _extract_text_from_content_stream(stream_bytes: bytes) -> str:
    """Parse PDF content operators (Tj, TJ, ', \", T*, Td, TD) into readable lines."""
    lines: list[str] = []
    current_line: list[str] = []

    i = 0
    n = len(stream_bytes)
    tokens: list[tuple[str, bytes]] = []

    while i < n:
        c = stream_bytes[i]
        if c in (9, 10, 12, 13, 32):
            i += 1
            continue
        if c == 37:  # % comment
            while i < n and stream_bytes[i] not in (10, 13):
                i += 1
            continue
        if c == 40:  # '(' literal string
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if stream_bytes[j] == 92:
                    j += 2
                    continue
                if stream_bytes[j] == 40:
                    depth += 1
                elif stream_bytes[j] == 41:
                    depth -= 1
                j += 1
            tokens.append(("STR", stream_bytes[i + 1 : j - 1]))
            i = j
            continue
        if c == 60:  # '<' hex string or '<<' dict
            if i + 1 < n and stream_bytes[i + 1] == 60:
                tokens.append(("OP", b"<<"))
                i += 2
                continue
            j = i + 1
            while j < n and stream_bytes[j] != 62:
                j += 1
            tokens.append(("HEX", stream_bytes[i + 1 : j]))
            i = j + 1
            continue
        if c == 91:  # '[' array
            tokens.append(("ARR_START", b"["))
            i += 1
            continue
        if c == 93:  # ']' array
            tokens.append(("ARR_END", b"]"))
            i += 1
            continue
        j = i
        while j < n and stream_bytes[j] not in (9, 10, 12, 13, 32, 40, 41, 60, 62, 91, 93, 37):
            j += 1
        tokens.append(("WORD", stream_bytes[i:j]))
        i = j

    # Walk tokens to reconstruct text
    idx = 0
    tlen = len(tokens)
    while idx < tlen:
        kind, val = tokens[idx]
        if kind == "WORD" and val in (b"Tj", b"'", b'"'):
            # Look back for preceding string
            if idx > 0 and tokens[idx - 1][0] in ("STR", "HEX"):
                s = (
                    _decode_pdf_literal(tokens[idx - 1][1])
                    if tokens[idx - 1][0] == "STR"
                    else _decode_pdf_hex(tokens[idx - 1][1])
                )
                if val in (b"'", b'"') and current_line:
                    lines.append("".join(current_line).strip())
                    current_line = []
                current_line.append(s)
        elif kind == "WORD" and val == b"TJ":
            # Look back to ARR_START
            k = idx - 1
            parts: list[str] = []
            while k >= 0 and tokens[k][0] != "ARR_START":
                if tokens[k][0] == "STR":
                    parts.append(_decode_pdf_literal(tokens[k][1]))
                elif tokens[k][0] == "HEX":
                    parts.append(_decode_pdf_hex(tokens[k][1]))
                elif tokens[k][0] == "WORD":
                    try:
                        kern = float(tokens[k][1])
                        if kern < -180:
                            parts.append(" ")
                    except ValueError:
                        pass
                k -= 1
            current_line.append("".join(reversed(parts)))
        elif kind == "WORD" and val in (b"T*", b"Td", b"TD", b"Tm", b"ET"):
            if current_line:
                joined = "".join(current_line).strip()
                if joined:
                    lines.append(joined)
                current_line = []
        idx += 1

    if current_line:
        joined = "".join(current_line).strip()
        if joined:
            lines.append(joined)

    return "\n".join(lines)


def _parse_pdf_objects(pdf_bytes: bytes) -> dict[int, bytes]:
    """Extract indirect objects `N G obj ... endobj`."""
    objects: dict[int, bytes] = {}
    for match in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)\bendobj\b", pdf_bytes, re.DOTALL):
        obj_num = int(match.group(1))
        objects[obj_num] = match.group(2).strip()
    return objects


def _extract_stream_payload(obj_body: bytes) -> bytes | None:
    m = re.search(rb"<<(.*?)>>\s*stream\r?\n(.*?)\r?\n?endstream", obj_body, re.DOTALL)
    if not m:
        return None
    header, raw_stream = m.group(1), m.group(2)
    if b"/FlateDecode" in header:
        try:
            return zlib.decompress(raw_stream)
        except zlib.error:
            try:
                return zlib.decompress(raw_stream.rstrip(b"\r\n"))
            except zlib.error:
                return None
    return raw_stream


def extract_pdf_pages(pdf_bytes: bytes) -> list[tuple[int, str]]:
    """Return list of (1-based page_number, page_text) from a PDF byte payload."""
    try:
        import io
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages: list[tuple[int, str]] = []
        for idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append((idx, text))
        if pages:
            return pages
    except ImportError:
        pass
    except Exception:
        pass

    # Pure-Python fallback
    objects = _parse_pdf_objects(pdf_bytes)
    page_objs: list[tuple[int, bytes]] = []
    for obj_id, body in sorted(objects.items()):
        if re.search(rb"/Type\s*/Page\b", body) and not re.search(rb"/Type\s*/Pages\b", body):
            page_objs.append((obj_id, body))

    pages_out: list[tuple[int, str]] = []
    for page_num, (_, body) in enumerate(page_objs, start=1):
        stream_ids: list[int] = []
        arr_match = re.search(rb"/Contents\s*\[(.*?)\]", body, re.DOTALL)
        if arr_match:
            stream_ids = [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", arr_match.group(1))]
        else:
            single_match = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", body)
            if single_match:
                stream_ids = [int(single_match.group(1))]

        page_chunks: list[str] = []
        for sid in stream_ids:
            stream_obj = objects.get(sid)
            if not stream_obj:
                continue
            payload = _extract_stream_payload(stream_obj)
            if payload:
                txt = _extract_text_from_content_stream(payload)
                if txt:
                    page_chunks.append(txt)

        joined = "\n".join(page_chunks).strip()
        if joined:
            pages_out.append((page_num, joined))

    # Last-resort scan across all streams if page tree had unusual structure
    if not pages_out:
        collected: list[str] = []
        for _, body in sorted(objects.items()):
            payload = _extract_stream_payload(body)
            if payload and b"BT" in payload and b"ET" in payload:
                txt = _extract_text_from_content_stream(payload)
                if txt:
                    collected.append(txt)
        if collected:
            pages_out.append((1, "\n\n".join(collected)))

    return pages_out


def _escape_pdf_literal(text: str) -> bytes:
    encoded = text.encode("cp1252", errors="replace")
    out = bytearray()
    for b in encoded:
        if b in (40, 41, 92):  # (, ), \
            out.append(92)
        out.append(b)
    return bytes(out)


def _wrap_line(text: str, max_chars: int = 86) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def create_simple_pdf(output_path: Path, title: str, pages_paragraphs: list[list[str]]) -> bytes:
    """Create a valid multi-page PDF with WinAnsiEncoding so accents (es-MX / yua) extract cleanly."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Object numbering:
    # 1: Catalog
    # 2: Pages
    # 3: Font (Helvetica with WinAnsiEncoding)
    # 4..: Page + Content pairs
    objects: dict[int, bytes] = {}
    page_ids: list[int] = []
    next_id = 4

    for page_idx, paragraphs in enumerate(pages_paragraphs, start=1):
        lines: list[str] = []
        if page_idx == 1:
            lines.append(title)
            lines.append("=" * min(len(title), 72))
            lines.append("")
        for para in paragraphs:
            for line in _wrap_line(para, 84):
                lines.append(line)
            lines.append("")

        stream_cmds = [b"BT", b"/F1 11 Tf", b"50 760 Td", b"15 TL"]
        for idx, line in enumerate(lines[:44]):
            esc = _escape_pdf_literal(line)
            if idx == 0:
                stream_cmds.append(b"(" + esc + b") Tj")
            else:
                stream_cmds.append(b"T* (" + esc + b") Tj")
        stream_cmds.append(b"ET")
        raw_stream = b"\n".join(stream_cmds)
        compressed = zlib.compress(raw_stream)

        content_id = next_id
        page_id = next_id + 1
        next_id += 2
        page_ids.append(page_id)

        objects[content_id] = (
            f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + compressed
            + b"\nendstream"
        )
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")
    objects[3] = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )

    chunks: list[bytes] = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
    offsets: dict[int, int] = {}
    cursor = len(chunks[0])

    max_id = max(objects.keys())
    for oid in range(1, max_id + 1):
        body = objects[oid]
        entry = f"{oid} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        offsets[oid] = cursor
        chunks.append(entry)
        cursor += len(entry)

    xref_pos = cursor
    xref_lines = [f"xref\n0 {max_id + 1}\n0000000000 65535 f \n".encode("ascii")]
    for oid in range(1, max_id + 1):
        xref_lines.append(f"{offsets[oid]:010d} 00000 n \n".encode("ascii"))

    trailer = (
        f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    ).encode("ascii")

    pdf_bytes = b"".join(chunks + xref_lines + [trailer])
    output_path.write_bytes(pdf_bytes)
    return pdf_bytes
