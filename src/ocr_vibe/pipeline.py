"""Pipeline-Orchestrator: .eml -> OCR -> REST-POST."""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .config import Config
from .email_parser import ParsedEmail, RawAttachment, parse_eml
from .models import Attachment, Case
from .ocr_client import OCRClient
from .publisher import CasePublisher

log = logging.getLogger(__name__)


class Pipeline:
    def __init__(
        self,
        config: Config,
        ocr_client: OCRClient,
        publisher: CasePublisher,
    ):
        self._config = config
        self._ocr = ocr_client
        self._publisher = publisher

    # ---------------------------------------------------------------- public

    def run(self) -> dict[str, int]:
        """Verarbeitet alle .eml-Dateien im Input-Ordner.

        Returns:
            Zaehler: processed / failed
        """
        eml_files = sorted(self._config.input_dir.glob("*.eml"))
        if not eml_files:
            log.info("Keine .eml-Dateien in %s", self._config.input_dir)
            return {"processed": 0, "failed": 0}

        log.info("Starte Pipeline fuer %d Mail(s)", len(eml_files))
        counts = {"processed": 0, "failed": 0}
        for eml in eml_files:
            try:
                self.process_single(eml)
                self._move(eml, self._config.processed_dir)
                counts["processed"] += 1
            except Exception as exc:
                log.exception("Fehler bei '%s': %s", eml.name, exc)
                self._move(eml, self._config.failed_dir)
                counts["failed"] += 1
        log.info("Fertig: %s", counts)
        return counts

    def process_single(self, eml_path: Path) -> Case:
        """Verarbeitet eine einzelne .eml-Datei end-to-end."""
        log.info("Verarbeite %s", eml_path.name)
        parsed = parse_eml(eml_path)
        case = self._build_case(parsed)

        # Lokales Backup des JSON, bevor wir posten
        self._write_backup(case)

        # Downstream posten
        self._publisher.publish(case)
        return case

    # ---------------------------------------------------------------- intern

    def _build_case(self, parsed: ParsedEmail) -> Case:
        attachments: list[Attachment] = []
        for raw in parsed.attachments:
            attachments.append(self._process_attachment(raw))

        return Case(
            case_id=parsed.case_id,
            email=parsed.metadata,
            attachments=attachments,
            pipeline_version=__version__,
            created_at=datetime.now(timezone.utc),
        )

    def _process_attachment(self, raw: RawAttachment) -> Attachment:
        base = Attachment(
            filename=raw.filename,
            content_type=raw.content_type,
            size_bytes=raw.size_bytes,
            kind=raw.kind,  # type: ignore[arg-type]
            sha256=raw.sha256,
        )
        if not raw.is_supported:
            log.info(
                "Ueberspringe '%s' (content-type %s, nicht OCR-faehig)",
                raw.filename,
                raw.content_type,
            )
            return base.model_copy(
                update={"ocr_error": f"unsupported content-type: {raw.content_type}"}
            )
        try:
            log.info("OCR: %s (%d bytes, %s)", raw.filename, raw.size_bytes, raw.content_type)
            result = self._ocr.process(content=raw.data, mime_type=raw.content_type)
            return base.model_copy(update={"ocr": result})
        except Exception as exc:
            log.exception("OCR fehlgeschlagen fuer '%s'", raw.filename)
            return base.model_copy(update={"ocr_error": str(exc)[:500]})

    def _write_backup(self, case: Case) -> None:
        target = self._config.output_dir / f"{case.case_id}.json"
        target.write_text(
            json.dumps(case.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        log.info("Lokales Backup: %s", target)

    @staticmethod
    def _move(src: Path, dst_dir: Path) -> None:
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / src.name
        # Kollision vermeiden
        if dst.exists():
            stem, suffix = dst.stem, dst.suffix
            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            dst = dst_dir / f"{stem}.{ts}{suffix}"
        shutil.move(str(src), str(dst))
