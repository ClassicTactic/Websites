"""Pitch decks and websites are rendered from Jinja templates."""
from __future__ import annotations

import json
import re
import shutil
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import ai
from .config import ROOT, Config
from .db import DB
from .terms import branding_enabled, branding_offer, money

env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48] or "site"


def price_str(cfg: Config) -> str:
    return money(cfg, cfg["pricing"]["setup_fee_cents"])


def _copy(cfg: Config, db: DB, lead_id: int) -> ai.SiteCopy:
    lead = dict(db.lead(lead_id))
    details = json.loads(lead["details"] or "{}")
    if "site_copy" in details:
        return ai.SiteCopy(**details["site_copy"])
    copy = ai.write_site_copy(cfg, lead, details)
    db.merge_details(lead_id, {"site_copy": copy.model_dump()})
    return copy


def build_deck(cfg: Config, db: DB, lead_id: int) -> Path:
    lead = dict(db.lead(lead_id))
    html = env.get_template("deck.html").render(
        lead=lead, biz=cfg["business"], copy=_copy(cfg, db, lead_id),
        slug=slugify(lead["name"]), price=price_str(cfg),
        hosting_price=money(cfg, cfg["pricing"]["hosting_monthly_cents"]),
        terms_url=cfg["business"]["public_base_url"].rstrip("/") + "/terms",
        branding_offer=branding_offer(cfg).split(": ", 1)[1] if branding_enabled(cfg) else None)
    out = cfg.data_dir / "decks" / f"{lead['token']}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return out


def build_site(cfg: Config, db: DB, lead_id: int) -> dict[str, Path]:
    """Writes two versions: a watermarked noindex preview, and the clean release kept private until paid."""
    lead = dict(db.lead(lead_id))
    details = json.loads(lead["details"] or "{}")
    # Re-generate copy now that we know more from the owner's reply.
    details.pop("site_copy", None)
    db.conn.execute("UPDATE leads SET details=? WHERE id=?", (json.dumps(details), lead_id)); db.conn.commit()
    copy = _copy(cfg, db, lead_id)
    ctx = dict(lead=lead, copy=copy, hours=details.get("hours"), year=date.today().year)
    base = cfg.data_dir / "sites" / lead["token"]
    if base.exists():
        shutil.rmtree(base)
    (base / "preview").mkdir(parents=True)
    (base / "release").mkdir(parents=True)
    (base / "preview" / "index.html").write_text(env.get_template("site.html").render(preview=True, **ctx))
    (base / "release" / "index.html").write_text(env.get_template("site.html").render(preview=False, **ctx))
    db.set_stage(lead_id, "site_built")
    return {"preview": base / "preview", "release": base / "release"}
