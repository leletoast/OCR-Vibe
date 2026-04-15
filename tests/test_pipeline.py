"""End-to-end-Test der Pipeline mit gemockten Cloud-Calls."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from ocr_vibe.config import Config
from ocr_vibe.models import Case, OCRResult
from ocr_vibe.pipeline import Pipeline


class FakeOCRClient:
    def __init__(self, result: OCRResult):
        self._result = result
        self.calls: list[dict[str, Any]] = []

    def process(self, *, content: bytes, mime_type: str) -> OCRResult:
        self.calls.append({"size": len(content), "mime_type": mime_type})
        return self._result


class CapturingPublisher:
    def __init__(self) -> None:
        self.published: list[Case] = []

    def publish(self, case: Case) -> None:
        self.published.append(case)


def test_pipeline_processes_email_end_to_end(
    tmp_config: Config, sample_eml: Path, fake_ocr_result: OCRResult
) -> None:
    # Mail in Input-Ordner kopieren
    shutil.copy(sample_eml, tmp_config.input_dir / sample_eml.name)

    ocr = FakeOCRClient(fake_ocr_result)
    publisher = CapturingPublisher()
    pipeline = Pipeline(tmp_config, ocr, publisher)

    counts = pipeline.run()

    assert counts == {"processed": 1, "failed": 0}
    assert len(publisher.published) == 1
    case = publisher.published[0]

    # 3 Anhaenge (pdf, png, zip) - OCR nur auf 2 (pdf+png)
    assert len(case.attachments) == 3
    ocr_successful = [a for a in case.attachments if a.ocr is not None]
    assert len(ocr_successful) == 2
    assert len(ocr.calls) == 2

    # Zip hat ocr_error
    zip_att = next(a for a in case.attachments if a.filename == "archiv.zip")
    assert zip_att.ocr is None
    assert zip_att.ocr_error is not None
    assert "unsupported" in zip_att.ocr_error

    # Backup wurde geschrieben
    backups = list(tmp_config.output_dir.glob("*.json"))
    assert len(backups) == 1
    with backups[0].open() as f:
        payload = json.load(f)
    assert payload["case_id"] == case.case_id
    assert payload["case_type"] == "ordnungsbusse"

    # Mail wurde in processed/ verschoben
    assert not any(tmp_config.input_dir.iterdir())
    processed = list(tmp_config.processed_dir.iterdir())
    assert len(processed) == 1


def test_pipeline_moves_failing_mails_to_failed(
    tmp_config: Config, sample_eml: Path, fake_ocr_result: OCRResult
) -> None:
    shutil.copy(sample_eml, tmp_config.input_dir / sample_eml.name)

    class ExplodingPublisher:
        def publish(self, case: Case) -> None:
            raise RuntimeError("downstream down")

    pipeline = Pipeline(tmp_config, FakeOCRClient(fake_ocr_result), ExplodingPublisher())
    counts = pipeline.run()

    assert counts == {"processed": 0, "failed": 1}
    assert not any(tmp_config.input_dir.iterdir())
    failed = list(tmp_config.failed_dir.iterdir())
    assert len(failed) == 1


def test_pipeline_handles_ocr_error_gracefully(
    tmp_config: Config, sample_eml: Path
) -> None:
    shutil.copy(sample_eml, tmp_config.input_dir / sample_eml.name)

    class FailingOCR:
        def process(self, *, content: bytes, mime_type: str):
            raise RuntimeError("quota exceeded")

    publisher = CapturingPublisher()
    pipeline = Pipeline(tmp_config, FailingOCR(), publisher)
    counts = pipeline.run()

    # OCR-Fehler sind pro Attachment, Pipeline laeuft durch
    assert counts == {"processed": 1, "failed": 0}
    case = publisher.published[0]
    errors = [a.ocr_error for a in case.attachments if a.ocr_error]
    # 2 OCR-Fehler (pdf+png) + 1 unsupported (zip)
    assert len(errors) == 3
    assert any("quota" in e for e in errors)
