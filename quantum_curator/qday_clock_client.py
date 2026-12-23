"""Read the published Q-day Clock artifacts and render the daily Bluesky post.

The Curator is a *consumer* of the clock here (the reverse of
``qday_export``, where it is the producer of the manifest). Both signed
artifacts are fetched over HTTPS from qwashed.com (icqubit.com until Dec 2026):

* ``data/clock_state.json``   — capability reading (hours to midnight)
* ``data/posture_state.json`` — posture reading (label + number), v0.3+

Verification: when ``QDAY_CLOCK_PUBKEY_B64`` is set in the environment
the embedded Ed25519 signature is checked against that pinned key via
``qday_clock.core.signing.verify_payload`` (the qday_clock package is
already a runtime dependency of ``qday-export`` on the K11 box). A
failed verification, or a pinned key with no verifier importable, fails
closed: nothing is posted. With no pinned key the artifact is trusted on
TLS alone and a warning is logged (rigor §8: the degraded path is loud).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

# The clock moved from icqubit.com to qwashed.com in Dec 2026 (icqubit.com now
# serves the ICQubit platform). The old host is kept as a fetch fallback for the
# transition only; the public link is the new home.
CLOCK_HOME = "https://qwashed.com"
CLOCK_STATE_URL = f"{CLOCK_HOME}/data/clock_state.json"
POSTURE_STATE_URL = f"{CLOCK_HOME}/data/posture_state.json"
CLOCK_LINK = CLOCK_HOME
LEGACY_HOST = "https://icqubit.com"
PUBKEY_ENV = "QDAY_CLOCK_PUBKEY_B64"
BLUESKY_LIMIT = 300


@dataclass(frozen=True)
class ClockReading:
    clock_hours: float
    band_low: float
    band_high: float
    generated_at: datetime
    posture_label: Optional[str] = None
    posture_reading: Optional[float] = None
    posture_generated_at: Optional[datetime] = None
    verified: bool = False


class ClockFetchError(RuntimeError):
    """Raised when an artifact cannot be fetched or fails verification."""


def _verify_if_pinned(payload: dict[str, Any], name: str) -> bool:
    """Return True when verified against the pinned key, False when no key
    is pinned (trust-on-TLS). Raise ClockFetchError on a failed check."""
    pinned = os.environ.get(PUBKEY_ENV, "").strip()
    if not pinned:
        logger.warning("%s not set; trusting %s on TLS alone", PUBKEY_ENV, name)
        return False
    sig = payload.get("signature")
    pub = payload.get("signing_pubkey")
    if not sig or not pub:
        raise ClockFetchError(f"{name}: missing signature fields")
    if pub != pinned:
        raise ClockFetchError(f"{name}: signing_pubkey does not match {PUBKEY_ENV}")
    try:
        from qday_clock.core.signing import verify_payload  # type: ignore
    except ImportError as exc:  # pinned key but no verifier → fail closed
        raise ClockFetchError(
            f"{name}: {PUBKEY_ENV} is set but qday_clock is not importable; refusing"
        ) from exc
    body = {k: v for k, v in payload.items() if k not in ("signature", "signing_pubkey")}
    if not verify_payload(body, sig, pub):
        raise ClockFetchError(f"{name}: Ed25519 signature does not verify")
    return True


def _get_json(client: httpx.Client, url: str) -> dict[str, Any]:
    resp = client.get(url)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict):
        raise ClockFetchError(f"{url}: payload is not a JSON object")
    return data


def _parse_dt(raw: Any) -> datetime:
    s = str(raw)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def fetch_clock_reading(
    clock_url: str = CLOCK_STATE_URL,
    posture_url: str | None = POSTURE_STATE_URL,
    *,
    timeout: float = 20.0,
) -> ClockReading:
    """Fetch both artifacts. The posture artifact is optional (a 404 is
    tolerated and logged); the clock artifact is required."""
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        try:
            clock = _get_json(client, clock_url)
        except httpx.HTTPError as exc:
            # transition (Dec 2026): if the new home does not serve yet, read the
            # old one, loudly, so the daily card and post do not go dark for a day
            if clock_url.startswith(CLOCK_HOME):
                legacy = clock_url.replace(CLOCK_HOME, LEGACY_HOST, 1)
                logger.warning("clock_state fetch from %s failed (%s); trying legacy host %s",
                               clock_url, exc, legacy)
                try:
                    clock = _get_json(client, legacy)
                    if posture_url and posture_url.startswith(CLOCK_HOME):
                        posture_url = posture_url.replace(CLOCK_HOME, LEGACY_HOST, 1)
                except httpx.HTTPError as exc2:
                    raise ClockFetchError(f"clock_state fetch failed on both hosts: {exc2}") from exc2
            else:
                raise ClockFetchError(f"clock_state fetch failed: {exc}") from exc
        verified = _verify_if_pinned(clock, "clock_state")

        posture: dict[str, Any] | None = None
        if posture_url:
            try:
                posture = _get_json(client, posture_url)
                _verify_if_pinned(posture, "posture_state")
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    logger.info("posture_state.json not published yet (404); clock-only post")
                    posture = None
                else:
                    raise ClockFetchError(f"posture_state fetch failed: {exc}") from exc
            except httpx.HTTPError as exc:
                raise ClockFetchError(f"posture_state fetch failed: {exc}") from exc

    return ClockReading(
        clock_hours=float(clock["clock_hours"]),
        band_low=float(clock["confidence_band_hours_low"]),
        band_high=float(clock["confidence_band_hours_high"]),
        generated_at=_parse_dt(clock["generated_at"]),
        posture_label=str(posture["posture_label"]) if posture else None,
        posture_reading=float(posture["posture_reading"]) if posture else None,
        posture_generated_at=_parse_dt(posture["generated_at"]) if posture else None,
        verified=verified,
    )


def render_clock_post(reading: ClockReading, *, post_date: date, link: str = CLOCK_LINK) -> str:
    """Render the daily Bluesky text, always within 300 characters.

    Wording mirrors the clock's own forbidden-language rules: it is a
    reading, not a forecast; the posture line says what it measures.
    """
    day = post_date.strftime("%b %-d, %Y")
    lines = [
        f"Q-day Clock, {day}: {reading.clock_hours:.1f} h to midnight "
        f"(band {reading.band_low:.1f}–{reading.band_high:.1f} h). "
        "A reading of public evidence on cryptographically relevant quantum computers, "
        "not a forecast.",
    ]
    if reading.posture_label and reading.posture_reading is not None:
        lines.append(
            f"Posture: {reading.posture_label} ({reading.posture_reading:.2f}) — "
            "what informed actors are doing, scored on costly public actions."
        )
    lines.append(link)
    text = "\n".join(lines)
    if len(text) > BLUESKY_LIMIT:
        # Drop the explanatory clause first, then the posture gloss.
        lines[0] = (
            f"Q-day Clock, {day}: {reading.clock_hours:.1f} h to midnight "
            f"(band {reading.band_low:.1f}–{reading.band_high:.1f} h). Not a forecast."
        )
        text = "\n".join(lines)
    if len(text) > BLUESKY_LIMIT and len(lines) == 3:
        lines[1] = f"Posture: {reading.posture_label} ({reading.posture_reading:.2f})."
        text = "\n".join(lines)
    if len(text) > BLUESKY_LIMIT:
        text = text[: BLUESKY_LIMIT - len(link) - 1].rstrip() + "\n" + link
    return text
