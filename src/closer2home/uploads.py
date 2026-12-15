"""Note-upload text extraction (Phase 5 clinician intake).

Owner decision December 15 (§12 item 15): plain text + PDF + DOC/docx; legacy .doc is
flagged for assessment - the binary format needs a converter or dedicated dependency and
is explicitly refused here rather than silently mangled.

PDF/DOCX parsers are lazy-imported so the library core stays stdlib-only: without the
`app` extra installed, those formats fail loud with install guidance instead of crashing
with an ImportError deep inside a widget callback. Empty extractions also fail loud -
an empty note must never masquerade as an intake.
"""

from __future__ import annotations


class UnsupportedUploadError(ValueError):
    """The uploaded file type is not supported for v1 intake."""


def extract_upload_text(data: bytes, filename: str) -> str:
    """Extract plain text from an uploaded clinical note (.txt/.pdf/.docx)."""
    if not data:
        raise ValueError("uploaded file is empty")
    name = (filename or "").lower()
    if name.endswith(".txt"):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{filename} is not valid UTF-8 text: {exc}") from exc
    elif name.endswith(".pdf"):
        text = _extract_pdf(data, filename)
    elif name.endswith(".docx"):
        text = _extract_docx(data, filename)
    else:
        raise UnsupportedUploadError(
            f"unsupported upload type {filename!r} - v1 accepts .txt/.pdf/.docx "
            "(legacy .doc is pending assessment; convert to .docx first)"
        )
    text = text.strip()
    if not text:
        raise ValueError(f"{filename} yielded no extractable text")
    return text


def _extract_pdf(data: bytes, filename: str) -> str:
    try:
        import io

        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "PDF parsing needs the 'app' extra: uv sync --extra app (or pip install pypdf)"
        ) from exc
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_docx(data: bytes, filename: str) -> str:
    try:
        import io

        from docx import Document
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "DOCX parsing needs the 'app' extra: uv sync --extra app (or pip install python-docx)"
        ) from exc
    document = Document(io.BytesIO(data))
    return "\n".join(p.text for p in document.paragraphs)
