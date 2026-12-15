"""Note-upload text extraction (Phase 5 clinician intake) - real bytes, no network."""

import io

import pytest

from closer2home.uploads import UnsupportedUploadError, extract_upload_text


def _minimal_pdf(text: str = "PDF upload test") -> bytes:
    """Hand-built single-page PDF with correct xref offsets (stdlib only)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF".encode()
    )
    return bytes(out)


def _minimal_docx(text: str = "DOCX upload test") -> bytes:
    """Real .docx built in memory with python-docx (a dev-group dependency)."""
    from docx import Document

    buffer = io.BytesIO()
    document = Document()
    document.add_paragraph(text)
    document.save(buffer)
    return buffer.getvalue()


def test_txt_roundtrip():
    note = "67 y/o F, lung cancer."
    assert extract_upload_text(note.encode(), "note.txt") == note


def test_pdf_real_bytes():
    out = extract_upload_text(_minimal_pdf(), "note.pdf")
    assert "PDF upload test" in out


def test_docx_real_bytes():
    out = extract_upload_text(_minimal_docx(), "note.docx")
    assert "DOCX upload test" in out


@pytest.mark.parametrize("filename", ["note.doc", "note.rtf", "note", ""])
def test_unsupported_types_fail_loud_with_guidance(filename):
    with pytest.raises(UnsupportedUploadError) as excinfo:
        extract_upload_text(b"whatever bytes", filename)
    assert ".docx" in str(excinfo.value)   # guidance mentions the conversion path


def test_empty_bytes_fail_before_parsing():
    with pytest.raises(ValueError):
        extract_upload_text(b"", "note.txt")


def test_whitespace_only_extraction_fails_loud():
    with pytest.raises(ValueError, match="no extractable text"):
        extract_upload_text("   \n ".encode(), "note.txt")


def test_bad_utf8_txt_fails_loud():
    with pytest.raises(ValueError, match="UTF-8"):
        extract_upload_text(b"\xff\xfe invalid", "note.txt")
