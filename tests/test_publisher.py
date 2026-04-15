"""Tests fuer den HTTP-Publisher."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
import requests

from ocr_vibe.config import Config
from ocr_vibe.models import Attachment, Case, EmailMetadata
from ocr_vibe.publisher import HttpCasePublisher, RetryableDownstreamError


def _make_case() -> Case:
    return Case(
        case_id="abc123",
        email=EmailMetadata(
            message_id="<x@y>",
            from_address="a@b.ch",
            to_addresses=["c@d.ch"],
            subject="Test",
            received_at=None,
            body_text="",
        ),
        attachments=[
            Attachment(
                filename="x.pdf",
                content_type="application/pdf",
                size_bytes=10,
                kind="pdf",
                sha256="0" * 64,
            )
        ],
        pipeline_version="0.1.0",
        created_at=datetime.now(timezone.utc),
    )


class FakeResponse:
    def __init__(self, status_code: int, text: str = ""):
        self.status_code = status_code
        self.text = text


class FakeSession:
    def __init__(self, responses: list[FakeResponse]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    def post(self, url, json, headers, timeout):
        self.calls.append({"url": url, "json": json, "headers": dict(headers)})
        return self._responses.pop(0)


def test_publish_sends_bearer_auth_and_succeeds_on_200(tmp_config: Config) -> None:
    session = FakeSession([FakeResponse(200, "ok")])
    publisher = HttpCasePublisher(tmp_config, session=session)  # type: ignore[arg-type]
    publisher.publish(_make_case())

    assert len(session.calls) == 1
    call = session.calls[0]
    assert call["url"] == tmp_config.downstream_url
    assert call["headers"]["Authorization"] == "Bearer test-token"
    assert call["headers"]["Content-Type"] == "application/json"
    assert call["json"]["case_id"] == "abc123"


def test_publish_retries_on_5xx_then_succeeds(
    tmp_config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Keine Wartezeit im Test
    monkeypatch.setattr("time.sleep", lambda _s: None)
    session = FakeSession(
        [FakeResponse(503, "down"), FakeResponse(502, "bad"), FakeResponse(201, "ok")]
    )
    publisher = HttpCasePublisher(tmp_config, session=session)  # type: ignore[arg-type]
    publisher.publish(_make_case())
    assert len(session.calls) == 3


def test_publish_raises_on_4xx_without_retry(tmp_config: Config) -> None:
    session = FakeSession([FakeResponse(400, "bad request")])
    publisher = HttpCasePublisher(tmp_config, session=session)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="400"):
        publisher.publish(_make_case())
    assert len(session.calls) == 1
