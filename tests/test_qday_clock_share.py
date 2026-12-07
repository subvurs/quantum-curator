"""Q-day Clock → Bluesky daily post (v1.9.1)."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

import httpx
import pytest

from quantum_curator import qday_clock_client as qc


def _reading(**kw) -> qc.ClockReading:
    base = dict(
        clock_hours=15.43,
        band_low=4.2,
        band_high=24.0,
        generated_at=datetime(2026, 12, 6, 20, 57, tzinfo=timezone.utc),
        posture_label="urgent",
        posture_reading=0.458,
        posture_generated_at=datetime(2026, 12, 6, 20, 57, tzinfo=timezone.utc),
        verified=True,
    )
    base.update(kw)
    return qc.ClockReading(**base)


def test_render_within_limit_and_mentions_both_readings() -> None:
    text = qc.render_clock_post(_reading(), post_date=date(2026, 12, 7))
    assert len(text) <= 300
    assert "15.4 h to midnight" in text
    assert "Posture: urgent (0.46)" in text
    assert text.endswith("https://icqubit.com")
    assert "predict" not in text.lower()


def test_render_clock_only_when_posture_missing() -> None:
    text = qc.render_clock_post(
        _reading(posture_label=None, posture_reading=None), post_date=date(2026, 12, 7)
    )
    assert "Posture" not in text and len(text) <= 300


def test_render_never_exceeds_300_with_long_label() -> None:
    text = qc.render_clock_post(
        _reading(posture_label="x" * 120), post_date=date(2026, 12, 7), link="https://icqubit.com"
    )
    assert len(text) <= 300 and text.endswith("https://icqubit.com")


def _transport(clock: dict | None, posture: dict | None, posture_status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("clock_state.json"):
            return httpx.Response(200, json=clock)
        if request.url.path.endswith("posture_state.json"):
            return httpx.Response(posture_status, json=posture or {})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def test_fetch_tolerates_missing_posture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(qc.PUBKEY_ENV, raising=False)
    clock = {
        "clock_hours": 15.43, "confidence_band_hours_low": 4.2,
        "confidence_band_hours_high": 24.0, "generated_at": "2026-12-06T20:57:33Z",
    }
    orig = httpx.Client

    def fake_client(*a, **kw):
        kw["transport"] = _transport(clock, None, 404)
        return orig(*a, **kw)

    monkeypatch.setattr(qc.httpx, "Client", fake_client)
    r = qc.fetch_clock_reading()
    assert r.clock_hours == 15.43 and r.posture_label is None and r.verified is False


def test_fetch_fails_closed_on_pinned_key_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(qc.PUBKEY_ENV, "AAAA")
    clock = {
        "clock_hours": 15.43, "confidence_band_hours_low": 4.2,
        "confidence_band_hours_high": 24.0, "generated_at": "2026-12-06T20:57:33Z",
        "signature": "sig", "signing_pubkey": "BBBB",
    }
    orig = httpx.Client

    def fake_client(*a, **kw):
        kw["transport"] = _transport(clock, None, 404)
        return orig(*a, **kw)

    monkeypatch.setattr(qc.httpx, "Client", fake_client)
    with pytest.raises(qc.ClockFetchError, match="does not match"):
        qc.fetch_clock_reading()


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("qday_clock") is None,
    reason="qday_clock not importable here",
)
def test_fetch_verifies_against_pinned_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from qday_clock.core.signing import SigningKey, sign_payload

    key = SigningKey.generate()
    body = {
        "clock_hours": 15.43, "confidence_band_hours_low": 4.2,
        "confidence_band_hours_high": 24.0, "generated_at": "2026-12-06T20:57:33Z",
    }
    sig, pub = sign_payload(body, key)
    clock = dict(body, signature=sig, signing_pubkey=pub)
    monkeypatch.setenv(qc.PUBKEY_ENV, pub)
    orig = httpx.Client

    def fake_client(*a, **kw):
        kw["transport"] = _transport(clock, None, 404)
        return orig(*a, **kw)

    monkeypatch.setattr(qc.httpx, "Client", fake_client)
    assert qc.fetch_clock_reading().verified is True
    # tamper → fail closed
    clock["clock_hours"] = 1.0
    with pytest.raises(qc.ClockFetchError, match="does not verify"):
        qc.fetch_clock_reading()


def test_clock_post_idempotency_table(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    from quantum_curator import config as cfg
    cfg.get_settings.cache_clear() if hasattr(cfg.get_settings, "cache_clear") else None
    from quantum_curator import db
    from quantum_curator.bluesky import is_clock_post_shared, record_clock_post_share
    db.init_db()
    assert not is_clock_post_shared("2026-12-07")
    record_clock_post_share("2026-12-07", "at://x", "cid", "text", clock_hours=15.4,
                            posture_label="urgent", posture_reading=0.458)
    assert is_clock_post_shared("2026-12-07")
