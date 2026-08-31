"""
Plain-text extraction per file type. Supports .txt, .md, .pdf for now.
Add a new branch here (and update ALLOWED_EXTENSIONS) to support more
types -- e.g. .docx via python-docx -- rather than scattering format
handling into the route.
"""

from pathlib import Path

from pypdf import PdfReader
import io

ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf"}


class UnsupportedFileTypeError(ValueError):
    pass


class EmptyExtractionError(ValueError):
    """Raised when extraction succeeds but yields no usable text (e.g. a scanned/image-only PDF)."""


def extract_text(filename: str, content: bytes) -> str:
    ext = Path(filename).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"Unsupported file type '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
        )

    if ext in (".txt", ".md"):
        text = content.decode("utf-8", errors="replace")
    elif ext == ".pdf":
        reader = PdfReader(io.BytesIO(content))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(pages)
    else:  # pragma: no cover - unreachable given ALLOWED_EXTENSIONS check above
        raise UnsupportedFileTypeError(ext)

    if not text.strip():
        raise EmptyExtractionError(
            f"No extractable text found in '{filename}' -- likely a scanned/image-only PDF or empty file"
        )

    return text