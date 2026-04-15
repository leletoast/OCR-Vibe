"""Pydantic-Datenmodelle fuer die Pipeline.

Das finale `Case`-Modell ist genau das JSON, das an das Fallmanagementsystem
geschickt wird. Es ist bewusst fachlich formuliert (Ordnungsbussenfall).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentKind = Literal["pdf", "image", "unknown"]


class OCRPage(BaseModel):
    """Seite-pro-Seite OCR-Resultat."""

    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    text: str
    language: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class OCRResult(BaseModel):
    """OCR-Ergebnis fuer einen einzelnen Anhang."""

    model_config = ConfigDict(extra="forbid")

    full_text: str
    pages: list[OCRPage] = Field(default_factory=list)
    mime_type: str
    processor: str  # z.B. "google-document-ai"
    processed_at: datetime


class Attachment(BaseModel):
    """Ein E-Mail-Anhang inkl. OCR-Ergebnis."""

    model_config = ConfigDict(extra="forbid")

    filename: str
    content_type: str
    size_bytes: int
    kind: DocumentKind
    sha256: str
    ocr: OCRResult | None = None
    ocr_error: str | None = None


class EmailMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str | None
    from_address: str | None
    to_addresses: list[str] = Field(default_factory=list)
    subject: str | None
    received_at: datetime | None
    body_text: str = ""


class Case(BaseModel):
    """Finales Fall-JSON, das an das Fallmanagementsystem gesendet wird."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(description="Eindeutige ID (sha256 der Quell-Mail)")
    case_type: Literal["ordnungsbusse"] = "ordnungsbusse"
    source: Literal["email"] = "email"
    email: EmailMetadata
    attachments: list[Attachment]
    pipeline_version: str
    created_at: datetime
