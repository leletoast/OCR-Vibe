"""REST-Publisher: sendet das Fall-JSON an das Fallmanagementsystem."""

from __future__ import annotations

import logging
from typing import Protocol

import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from .config import Config
from .models import Case

log = logging.getLogger(__name__)


class RetryableDownstreamError(Exception):
    """Vom Downstream gemeldeter, transienter Fehler (5xx)."""


class CasePublisher(Protocol):
    def publish(self, case: Case) -> None: ...


class HttpCasePublisher:
    """POST-Publisher mit Retry fuer Netzwerkfehler und 5xx-Antworten."""

    def __init__(self, config: Config, session: requests.Session | None = None):
        self._url = config.downstream_url
        self._timeout = config.downstream_timeout
        self._session = session or requests.Session()
        self._headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if config.downstream_auth_token:
            token = config.downstream_auth_token
            # Wenn der Kunde "Authorization" nutzt und kein Schema mitgibt: Bearer voranstellen
            if config.downstream_auth_header.lower() == "authorization" and not token.lower().startswith(
                ("bearer ", "basic ")
            ):
                token = f"Bearer {token}"
            self._headers[config.downstream_auth_header] = token

    @retry(
        retry=retry_if_exception_type(
            (requests.ConnectionError, requests.Timeout, RetryableDownstreamError)
        ),
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=2, min=2, max=16),
        reraise=True,
    )
    def publish(self, case: Case) -> None:
        payload = case.model_dump(mode="json")
        log.info("POST %s (case_id=%s)", self._url, case.case_id)
        resp = self._session.post(
            self._url,
            json=payload,
            headers=self._headers,
            timeout=self._timeout,
        )
        if 500 <= resp.status_code < 600:
            raise RetryableDownstreamError(
                f"Downstream 5xx: {resp.status_code} {resp.text[:200]}"
            )
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Downstream {resp.status_code}: {resp.text[:500]}"
            )
        log.info(
            "Fall %s erfolgreich gepostet (HTTP %d)", case.case_id, resp.status_code
        )
