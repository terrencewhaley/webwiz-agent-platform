"""Turn uploaded bytes and HTML into plain text."""

import asyncio
import re
from io import BytesIO

from bs4 import BeautifulSoup
from pypdf import PdfReader
from pypdf.errors import PdfReadError


class ExtractionError(ValueError):
    """The document was readable but yielded no usable text (or was corrupt)."""


def normalize_whitespace(text: str) -> str:
    """Collapse runs of spaces/tabs, keep paragraph breaks, trim the result."""
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\s*\n\s*\n\s*", "\n\n", text)  # 2+ newlines -> one paragraph break
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)  # single newlines (PDF line wraps) -> space
    return text.strip()


def _pdf_to_text(data: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except PdfReadError as exc:
        raise ExtractionError(f"Could not parse PDF: {exc}") from exc
    return "\n\n".join(pages)


async def extract_pdf(data: bytes) -> str:
    """PDF -> text. pypdf is CPU-bound, so it runs off the event loop."""
    text = normalize_whitespace(await asyncio.to_thread(_pdf_to_text, data))
    if not text:
        # Scanned/image-only PDFs have no text layer; OCR is out of scope.
        raise ExtractionError("PDF contains no extractable text (is it a scanned image?)")
    return text


def extract_txt(data: bytes) -> str:
    text = normalize_whitespace(data.decode("utf-8", errors="replace"))
    if not text:
        raise ExtractionError("Text file is empty")
    return text


def html_to_text(html: str) -> str:
    """Strip markup and page chrome (nav/footer/scripts), keep readable content."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "form"]):
        tag.decompose()
    root = soup.find("main") or soup.body or soup
    text = normalize_whitespace(root.get_text(separator="\n\n"))
    if not text:
        raise ExtractionError("Page contains no readable text")
    return text
