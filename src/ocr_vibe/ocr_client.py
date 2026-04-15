"""Google Document AI Client fuer OCR auf PDFs und Bildern."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Protocol

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from .config import Config
from .models import OCRPage, OCRResult

log = logging.getLogger(__name__)


class OCRClient(Protocol):
    """Protokoll fuer OCR-Clients (erleichtert Tests mit Fakes)."""

    def process(self, *, content: bytes, mime_type: str) -> OCRResult: ...


class DocumentAIClient:
    """Wrapper um google-cloud-documentai fuer synchronen OCR-Aufruf.

    Nutzt den `process_document`-Endpunkt (online, bis 30 Seiten / 20 MB).
    Fuer groessere Dokumente muesste man auf `batch_process_documents` wechseln.
    """

    PROCESSOR_NAME_ID = "google-document-ai"

    def __init__(self, config: Config):
        # Lazy-Import: tests sollen ohne google-cloud-documentai laufen koennen
        from google.api_core.client_options import ClientOptions
        from google.cloud import documentai

        self._documentai = documentai
        self._config = config
        self._client = documentai.DocumentProcessorServiceClient(
            client_options=ClientOptions(api_endpoint=config.api_endpoint)
        )
        log.info(
            "Document AI initialisiert: processor=%s endpoint=%s",
            config.processor_name,
            config.api_endpoint,
        )

    @retry(
        retry=retry_if_exception_type(Exception),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=16),
        reraise=True,
    )
    def process(self, *, content: bytes, mime_type: str) -> OCRResult:
        documentai = self._documentai
        request = documentai.ProcessRequest(
            name=self._config.processor_name,
            raw_document=documentai.RawDocument(content=content, mime_type=mime_type),
        )
        response = self._client.process_document(request=request)
        return _to_ocr_result(response.document, mime_type=mime_type)


def _to_ocr_result(document, *, mime_type: str) -> OCRResult:
    """Konvertiert documentai.Document in unser OCRResult-Modell."""
    full_text = document.text or ""
    pages: list[OCRPage] = []

    # Sprache (optional): nimm dominante Sprache der ersten Seite
    dominant_language: str | None = None
    for idx, page in enumerate(document.pages, start=1):
        page_text = _slice_page_text(full_text, page)
        conf = _page_confidence(page)
        page_lang = _page_language(page)
        if idx == 1:
            dominant_language = page_lang
        pages.append(
            OCRPage(
                page_number=idx,
                text=page_text,
                language=page_lang,
                confidence=conf,
            )
        )

    return OCRResult(
        full_text=full_text,
        pages=pages,
        mime_type=mime_type,
        processor=DocumentAIClient.PROCESSOR_NAME_ID,
        processed_at=datetime.now(timezone.utc),
    )


def _slice_page_text(full_text: str, page) -> str:
    """Extrahiert den Text einer Seite via text_anchor segments.

    Document AI liefert `document.text` als einen grossen String und
    jede Seite hat einen `layout.text_anchor` mit Start/End-Offsets.
    """
    anchor = getattr(page.layout, "text_anchor", None)
    if not anchor or not anchor.text_segments:
        return ""
    chunks: list[str] = []
    for seg in anchor.text_segments:
        start = int(seg.start_index or 0)
        end = int(seg.end_index or 0)
        chunks.append(full_text[start:end])
    return "".join(chunks).strip()


def _page_confidence(page) -> float | None:
    """Durchschnittliche Confidence der Seite."""
    confs = [b.confidence for b in page.blocks if b.layout and b.layout.confidence]
    if not confs:
        return None
    return round(sum(confs) / len(confs), 4)


def _page_language(page) -> str | None:
    langs = getattr(page, "detected_languages", None) or []
    if not langs:
        return None
    # Waehle die Sprache mit hoechster Confidence
    best = max(langs, key=lambda l: getattr(l, "confidence", 0.0))
    return getattr(best, "language_code", None) or None
