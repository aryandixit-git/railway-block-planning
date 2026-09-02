"""
Append-only, tamper-evident audit log (Master Plan §11 "Integrity", PRD FR9).

Every state-changing action calls log_action(...). Each row stores the hash of
the previous row (a hash chain), so any later edit/deletion breaks verification.
"""
import hashlib
import json
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))


def _compute_hash(prev_hash: Optional[str], row: dict) -> str:
    payload = (prev_hash or "") + _canonical(row)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def log_action(
    db: Session,
    *,
    actor_id: str,
    action: str,
    entity: str,
    before: Optional[dict] = None,
    after: Optional[dict] = None,
    plan_version_hash: Optional[str] = None,
) -> AuditLog:
    """Append one entry. Caller is responsible for the surrounding commit."""
    last = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    prev_hash = last.entry_hash if last else None

    # Naive UTC on purpose: the timestamp column is timezone-naive, so a tz-aware
    # value here would serialize with a +00:00 offset at write time but read back
    # without it — making verify_chain recompute a different hash and always
    # report the chain as tampered. Keep write and read byte-identical.
    ts = datetime.utcnow()
    body = {
        "actor_id": actor_id,
        "action": action,
        "entity": entity,
        "before": before,
        "after": after,
        "timestamp": ts.isoformat(),
        "plan_version_hash": plan_version_hash,
    }
    entry_hash = _compute_hash(prev_hash, body)

    row = AuditLog(
        actor_id=actor_id,
        action=action,
        entity=entity,
        before_state=before,
        after_state=after,
        timestamp=ts,
        plan_version_hash=plan_version_hash,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    db.add(row)
    db.flush()
    return row


def verify_chain(db: Session) -> bool:
    """Recompute the whole chain; returns False if any row was tampered with."""
    prev_hash = None
    for row in db.query(AuditLog).order_by(AuditLog.id.asc()).all():
        body = {
            "actor_id": row.actor_id,
            "action": row.action,
            "entity": row.entity,
            "before": row.before_state,
            "after": row.after_state,
            "timestamp": row.timestamp.isoformat() if row.timestamp else None,
            "plan_version_hash": row.plan_version_hash,
        }
        if row.prev_hash != prev_hash or row.entry_hash != _compute_hash(prev_hash, body):
            return False
        prev_hash = row.entry_hash
    return True
