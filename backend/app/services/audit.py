"""Append-only audit trail writer. Details must never contain secrets or full document text."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import AuditEvent


def audit(db: Session, actor: str, action: str, entity_type: str, entity_id: int | None, invoice_id: int | None = None, **details) -> None:
    db.add(AuditEvent(actor=actor, action=action, entity_type=entity_type, entity_id=entity_id, invoice_id=invoice_id,
                      details={k: (str(v) if v is not None and not isinstance(v, (int, float, bool, list, dict, str)) else v) for k, v in details.items()}))
