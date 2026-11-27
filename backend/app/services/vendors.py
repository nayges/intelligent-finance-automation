"""Vendor resolution against master data: tax ID > e-mail domain > fuzzy name (threshold 0.85)."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Vendor

_SUFFIX = re.compile(r"\b(inc|ltd|llc|corp|co|gmbh|limited|corporation|company)\b\.?", re.I)


def norm_name(s: str) -> str:
    s = _SUFFIX.sub("", s.lower())
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def resolve_vendor(db: Session, name: str | None, email: str | None, tax_ids: list[str]) -> tuple[Vendor | None, str]:
    vendors = db.scalars(select(Vendor)).all()
    for v in vendors:
        if v.tax_id and v.tax_id in tax_ids:
            return v, "tax_id"
    if email and "@" in email:
        dom = email.split("@", 1)[1]
        for v in vendors:
            if v.email and v.email.split("@", 1)[-1] == dom:
                return v, "email_domain"
    if name:
        n = norm_name(name)
        best, score = None, 0.0
        for v in vendors:
            r = SequenceMatcher(None, n, norm_name(v.name)).ratio()
            if r > score:
                best, score = v, r
        if best and score >= 0.85:
            return best, f"name~{score:.2f}"
    return None, "none"
