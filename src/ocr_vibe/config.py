"""Konfiguration der Pipeline, geladen aus Umgebungsvariablen / .env."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise EnvironmentError(
            f"Pflicht-Umgebungsvariable '{name}' fehlt. "
            f"Siehe .env.example fuer alle noetigen Werte."
        )
    return value


def _path(name: str, default: str) -> Path:
    path = Path(os.getenv(name, default)).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass(frozen=True)
class Config:
    # GCP / Document AI
    gcp_project_id: str
    gcp_location: str
    gcp_processor_id: str

    # I/O
    input_dir: Path
    output_dir: Path
    processed_dir: Path
    failed_dir: Path

    # Downstream
    downstream_url: str
    downstream_auth_token: str | None
    downstream_auth_header: str
    downstream_timeout: int

    # Logging
    log_level: str

    @property
    def processor_name(self) -> str:
        """Vollqualifizierter Processor-Ressourcenname fuer Document AI."""
        return (
            f"projects/{self.gcp_project_id}"
            f"/locations/{self.gcp_location}"
            f"/processors/{self.gcp_processor_id}"
        )

    @property
    def api_endpoint(self) -> str:
        """Regionaler API-Endpoint (wichtig fuer non-US Regionen)."""
        return f"{self.gcp_location}-documentai.googleapis.com"


def load_config() -> Config:
    return Config(
        gcp_project_id=_require("GCP_PROJECT_ID"),
        gcp_location=os.getenv("GCP_LOCATION", "eu"),
        gcp_processor_id=_require("GCP_PROCESSOR_ID"),
        input_dir=_path("INPUT_DIR", "./input"),
        output_dir=_path("OUTPUT_DIR", "./output"),
        processed_dir=_path("PROCESSED_DIR", "./processed"),
        failed_dir=_path("FAILED_DIR", "./failed"),
        downstream_url=_require("DOWNSTREAM_URL"),
        downstream_auth_token=os.getenv("DOWNSTREAM_AUTH_TOKEN") or None,
        downstream_auth_header=os.getenv("DOWNSTREAM_AUTH_HEADER", "Authorization"),
        downstream_timeout=int(os.getenv("DOWNSTREAM_TIMEOUT", "30")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
