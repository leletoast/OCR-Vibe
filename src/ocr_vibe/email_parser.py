"""Parsen von .eml-Dateien zu strukturierten Mail- und Anhangsdaten."""

from __future__ import annotations

import email
import hashlib
import logging
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

from .models import EmailMetadata

log = logging.getLogger(__name__)

# MIME-Typen, die wir via OCR verarbeiten
SUPPORTED_MIME_TYPES: set[str] = {
    "application/pdf",
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/tiff",
    "image/tif",
    "image/bmp",
    "image/gif",
    "image/webp",
}


@dataclass
class RawAttachment:
    """Rohes Anhangsobjekt vor OCR."""

    filename: str
    content_type: str
    data: bytes

    @property
    def size_bytes(self) -> int:
        return len(self.data)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def kind(self) -> str:
        if self.content_type == "application/pdf":
            return "pdf"
        if self.content_type.startswith("image/"):
            return "image"
        return "unknown"

    @property
    def is_supported(self) -> bool:
        return self.content_type.lower() in SUPPORTED_MIME_TYPES


@dataclass
class ParsedEmail:
    metadata: EmailMetadata
    attachments: list[RawAttachment]
    raw_bytes: bytes  # fuer case_id-Hash

    @property
    def case_id(self) -> str:
        """Deterministische Fall-ID = sha256 der Roh-Mail."""
        return hashlib.sha256(self.raw_bytes).hexdigest()[:32]


def _extract_body_text(msg: EmailMessage) -> str:
    """Extrahiert den Plaintext-Body der Mail (bevorzugt text/plain, sonst stripped HTML)."""
    if msg.is_multipart():
        # 1. Versuch: text/plain
        for part in msg.walk():
            if (
                part.get_content_type() == "text/plain"
                and "attachment" not in (part.get("Content-Disposition") or "")
            ):
                try:
                    return part.get_content().strip()
                except (LookupError, UnicodeDecodeError):
                    payload = part.get_payload(decode=True) or b""
                    return payload.decode("utf-8", errors="replace").strip()
        # 2. Versuch: text/html - sehr simple Tag-Entfernung
        for part in msg.walk():
            if (
                part.get_content_type() == "text/html"
                and "attachment" not in (part.get("Content-Disposition") or "")
            ):
                try:
                    html = part.get_content()
                except (LookupError, UnicodeDecodeError):
                    payload = part.get_payload(decode=True) or b""
                    html = payload.decode("utf-8", errors="replace")
                return _strip_html(html)
        return ""

    # Nicht-multipart
    if msg.get_content_type() == "text/plain":
        try:
            return msg.get_content().strip()
        except (LookupError, UnicodeDecodeError):
            payload = msg.get_payload(decode=True) or b""
            return payload.decode("utf-8", errors="replace").strip()
    return ""


def _strip_html(html: str) -> str:
    """Sehr einfache HTML-zu-Text-Konvertierung ohne externe Dependency."""
    import re

    # Script/Style entfernen
    html = re.sub(r"<(script|style).*?>.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    # Tags entfernen
    text = re.sub(r"<[^>]+>", " ", html)
    # HTML-Entities decodieren
    import html as html_mod

    text = html_mod.unescape(text)
    # Mehrfach-Whitespace normalisieren
    return re.sub(r"\s+", " ", text).strip()


def _extract_attachments(msg: EmailMessage) -> list[RawAttachment]:
    attachments: list[RawAttachment] = []
    for part in msg.iter_attachments() if msg.is_multipart() else []:
        filename = part.get_filename() or "unnamed"
        content_type = (part.get_content_type() or "application/octet-stream").lower()
        try:
            data = part.get_payload(decode=True) or b""
        except Exception as exc:  # pragma: no cover - defensive
            log.warning("Konnte Anhang '%s' nicht dekodieren: %s", filename, exc)
            continue
        if not data:
            continue
        attachments.append(
            RawAttachment(filename=filename, content_type=content_type, data=data)
        )
    return attachments


def parse_eml(path: Path) -> ParsedEmail:
    """Parst eine .eml-Datei und gibt Metadaten + Anhaenge zurueck."""
    raw = path.read_bytes()
    msg: EmailMessage = email.message_from_bytes(raw, policy=email.policy.default)  # type: ignore[assignment]

    received_at = None
    if msg["Date"]:
        try:
            received_at = parsedate_to_datetime(msg["Date"])
        except (TypeError, ValueError):
            received_at = None

    to_addresses = [addr for _, addr in getaddresses(msg.get_all("To", []))]
    from_addresses = [addr for _, addr in getaddresses(msg.get_all("From", []))]

    metadata = EmailMetadata(
        message_id=msg.get("Message-ID"),
        from_address=from_addresses[0] if from_addresses else None,
        to_addresses=to_addresses,
        subject=msg.get("Subject"),
        received_at=received_at,
        body_text=_extract_body_text(msg),
    )

    attachments = _extract_attachments(msg)
    log.info(
        "Mail '%s' geparst: %d Anhaenge, %d davon OCR-faehig",
        path.name,
        len(attachments),
        sum(1 for a in attachments if a.is_supported),
    )
    return ParsedEmail(metadata=metadata, attachments=attachments, raw_bytes=raw)
