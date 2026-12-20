"""Bayesian Knowledge Tracing with forgetting. Forgetting is computed on read, never stored."""
import math
from datetime import datetime, timedelta, timezone

P_INIT, P_LEARN, P_GUESS, P_SLIP = 0.22, 0.20, 0.18, 0.12
FORGET_PER_DAY = 0.03


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def yesterday() -> str:
    return (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()


def effective(p: float, last_iso, ref=None) -> float:
    """Mastery after forgetting. Same inputs -> same output (no drift)."""
    if not last_iso:
        return p
    try:
        ref = ref or datetime.now(timezone.utc)
        days = max(0.0, (ref - datetime.fromisoformat(last_iso)).total_seconds() / 86400)
    except Exception:
        return p
    out = P_INIT + (p - P_INIT) * math.exp(-FORGET_PER_DAY * days)
    return min(0.98, max(0.02, out))


def update(p_eff: float, correct: bool, difficulty: float) -> float:
    if correct:
        pc = p_eff * (1 - P_SLIP) + (1 - p_eff) * P_GUESS
        post = p_eff * (1 - P_SLIP) / max(pc, 1e-9)
    else:
        pi = p_eff * P_SLIP + (1 - p_eff) * (1 - P_GUESS)
        post = p_eff * P_SLIP / max(pi, 1e-9)
    lr = P_LEARN * (1.0 + 0.35 * (1.0 - min(1.0, max(0.0, difficulty))))
    return min(0.98, max(0.02, post + (1 - post) * lr))


def is_due(p_stored: float, p_eff: float, attempts: int) -> bool:
    """Needs review: student knew it, but forgetting has eaten >= 8 points."""
    return attempts > 0 and (p_stored - p_eff) >= 0.08


def difficulty_for(p_eff: float):
    if p_eff < 0.4:
        return "Easy", 0.25
    if p_eff < 0.7:
        return "Medium", 0.5
    return "Hard", 0.8
