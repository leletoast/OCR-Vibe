"""Gemeinsame Pytest-Fixtures."""

from __future__ import annotations

from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

import pytest

from ocr_vibe.config import Config
from ocr_vibe.models import OCRPage, OCRResult


@pytest.fixture
def tmp_config(tmp_path: Path) -> Config:
    return Config(
        gcp_project_id="test-project",
        gcp_location="eu",
        gcp_processor_id="test-processor",
        input_dir=tmp_path / "input",
        output_dir=tmp_path / "output",
        processed_dir=tmp_path / "processed",
        failed_dir=tmp_path / "failed",
        downstream_url="https://example.com/api/cases",
        downstream_auth_token="test-token",
        downstream_auth_header="Authorization",
        downstream_timeout=5,
        log_level="INFO",
    )


@pytest.fixture(autouse=True)
def _mkdirs(tmp_config: Config) -> None:
    for d in (
        tmp_config.input_dir,
        tmp_config.output_dir,
        tmp_config.processed_dir,
        tmp_config.failed_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)


@pytest.fixture
def fake_ocr_result() -> OCRResult:
    return OCRResult(
        full_text="Ordnungsbusse CHF 40 wegen Geschwindigkeitsueberschreitung.",
        pages=[
            OCRPage(
                page_number=1,
                text="Ordnungsbusse CHF 40 wegen Geschwindigkeitsueberschreitung.",
                language="de",
                confidence=0.98,
            )
        ],
        mime_type="application/pdf",
        processor="google-document-ai",
        processed_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def sample_eml(tmp_path: Path) -> Path:
    """Erzeugt eine .eml-Datei mit zwei Anhaengen (PDF + PNG)."""
    msg = EmailMessage()
    msg["From"] = "versicherter@example.ch"
    msg["To"] = "rechtsschutz@example.ch"
    msg["Subject"] = "Ordnungsbusse Sachverhalt"
    msg["Message-ID"] = "<abc123@example.ch>"
    msg["Date"] = "Mon, 15 Apr 2024 08:00:00 +0200"
    msg.set_content(
        "Guten Tag\n\nIch habe eine Busse erhalten und moechte diese anfechten.\n\n"
        "Im Anhang der Bussenzettel.\n\nMit freundlichen Gruessen"
    )
    # Fake PDF
    msg.add_attachment(
        b"%PDF-1.4 fake pdf content",
        maintype="application",
        subtype="pdf",
        filename="bussenzettel.pdf",
    )
    # Fake PNG
    png_magic = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    msg.add_attachment(
        png_magic,
        maintype="image",
        subtype="png",
        filename="foto.png",
    )
    # Nicht-OCR-Anhang (zip) - soll uebersprungen werden
    msg.add_attachment(
        b"PK\x03\x04fake zip",
        maintype="application",
        subtype="zip",
        filename="archiv.zip",
    )

    path = tmp_path / "test.eml"
    path.write_bytes(bytes(msg))
    return path
