"""Deterministic PDF and TXT site report text extractor."""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
import re
import zlib

SUPPORTED_EXTENSIONS = {".txt", ".pdf"}
_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\n?endstream", re.DOTALL)
_PDF_LITERAL_RE = re.compile(rb"\((?:\\.|[^\\()])*\)")


def _unescape_pdf_literal(token: bytes) -> str:
    inner = token[1:-1]
    inner = inner.replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\\", b"\\")
    return inner.decode("latin-1", errors="ignore")


def _decode_pdf_stream(raw_stream: bytes) -> bytes:
    stripped = raw_stream.strip()
    for decoder in (
        lambda payload: zlib.decompress(base64.a85decode(payload, adobe=True)),
        lambda payload: zlib.decompress(base64.a85decode(payload, adobe=False)),
        lambda payload: zlib.decompress(payload),
    ):
        try:
            return decoder(stripped)
        except (ValueError, zlib.error):
            continue
    return stripped


def _extract_pdf_bytes_fallback(pdf_bytes: bytes) -> str:
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Invalid or corrupted PDF site report")
    lines: list[str] = []
    for raw_stream in _PDF_STREAM_RE.findall(pdf_bytes):
        decoded = _decode_pdf_stream(raw_stream)
        fragments = [_unescape_pdf_literal(match) for match in _PDF_LITERAL_RE.findall(decoded)]
        text_line = "".join(fragments).strip()
        if text_line:
            lines.append(text_line)
    extracted = "\n".join(lines).strip()
    if not extracted:
        raise ValueError("Invalid or corrupted PDF site report: no readable text found")
    return extracted


def _extract_pdf_bytes(pdf_bytes: bytes) -> str:
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Invalid or corrupted PDF site report")
    try:
        import fitz

        document = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            text = "\n".join(page.get_text() for page in document).strip()
        finally:
            document.close()
        if not text:
            raise ValueError("Invalid or corrupted PDF site report: no readable text found")
        return text
    except ImportError:
        pass
    try:
        import pdfplumber

        with pdfplumber.open(BytesIO(pdf_bytes)) as document:
            text = "\n".join((page.extract_text() or "") for page in document.pages).strip()
        if not text:
            raise ValueError("Invalid or corrupted PDF site report: no readable text found")
        return text
    except ImportError:
        pass
    return _extract_pdf_bytes_fallback(pdf_bytes)


def extract_report_text(report_bytes: bytes, filename: str) -> str:
    if not report_bytes:
        raise ValueError("Site report file is empty")
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported site report format '{suffix or 'unknown'}'; use PDF or TXT")
    if suffix == ".txt":
        try:
            text = report_bytes.decode("utf-8-sig").strip()
        except UnicodeDecodeError as error:
            raise ValueError("Invalid or corrupted TXT site report encoding") from error
        if not text:
            raise ValueError("Site report file is empty")
        return text
    return _extract_pdf_bytes(report_bytes)
