"""Tests fuer den E-Mail-Parser."""

from __future__ import annotations

from pathlib import Path

from ocr_vibe.email_parser import parse_eml


def test_parse_eml_extracts_metadata(sample_eml: Path) -> None:
    parsed = parse_eml(sample_eml)

    assert parsed.metadata.from_address == "versicherter@example.ch"
    assert "rechtsschutz@example.ch" in parsed.metadata.to_addresses
    assert parsed.metadata.subject == "Ordnungsbusse Sachverhalt"
    assert parsed.metadata.message_id == "<abc123@example.ch>"
    assert "Busse" in parsed.metadata.body_text


def test_parse_eml_extracts_attachments(sample_eml: Path) -> None:
    parsed = parse_eml(sample_eml)

    filenames = {a.filename for a in parsed.attachments}
    assert filenames == {"bussenzettel.pdf", "foto.png", "archiv.zip"}

    pdf = next(a for a in parsed.attachments if a.filename == "bussenzettel.pdf")
    assert pdf.kind == "pdf"
    assert pdf.is_supported
    assert pdf.size_bytes > 0
    assert len(pdf.sha256) == 64

    png = next(a for a in parsed.attachments if a.filename == "foto.png")
    assert png.kind == "image"
    assert png.is_supported

    zip_att = next(a for a in parsed.attachments if a.filename == "archiv.zip")
    assert zip_att.kind == "unknown"
    assert not zip_att.is_supported


def test_case_id_is_deterministic(sample_eml: Path) -> None:
    a = parse_eml(sample_eml)
    b = parse_eml(sample_eml)
    assert a.case_id == b.case_id
    assert len(a.case_id) == 32
