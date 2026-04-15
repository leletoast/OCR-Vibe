"""CLI-Einstiegspunkt: `python -m ocr_vibe` oder `ocr-vibe`."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import configure_logging, load_config
from .ocr_client import DocumentAIClient
from .pipeline import Pipeline
from .publisher import HttpCasePublisher

log = logging.getLogger("ocr_vibe")


def _build_pipeline() -> Pipeline:
    config = load_config()
    configure_logging(config.log_level)
    ocr = DocumentAIClient(config)
    publisher = HttpCasePublisher(config)
    return Pipeline(config=config, ocr_client=ocr, publisher=publisher)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ocr-vibe",
        description="OCR-Pipeline fuer Ordnungsbussenfaelle (Rechtsschutz).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("run", help="Verarbeite alle .eml-Dateien im INPUT_DIR")

    one = sub.add_parser("process", help="Verarbeite eine einzelne .eml-Datei")
    one.add_argument("eml", type=Path, help="Pfad zu einer .eml-Datei")

    args = parser.parse_args(argv)

    try:
        pipeline = _build_pipeline()
    except EnvironmentError as exc:
        print(f"Konfigurationsfehler: {exc}", file=sys.stderr)
        return 2

    if args.command == "run":
        counts = pipeline.run()
        return 0 if counts["failed"] == 0 else 1

    if args.command == "process":
        try:
            case = pipeline.process_single(args.eml)
        except Exception as exc:
            log.exception("Pipeline-Fehler: %s", exc)
            return 1
        print(f"Fall {case.case_id} verarbeitet ({len(case.attachments)} Anhang/Anhaenge)")
        return 0

    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
