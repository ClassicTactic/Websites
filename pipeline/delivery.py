"""Step 5: release the finished site to the owner, only after the invoice is paid."""
from __future__ import annotations

import shutil

from . import billing, mailer, terms
from .config import Config
from .db import DB, now
from .outreach import links


def on_paid(cfg: Config, db: DB, lead_id: int) -> None:
    if cfg.approval("release"):
        db.log(lead_id, "release_pending_approval", {})
        return
    if db.lead(lead_id)["hosting_choice"] == "undecided":
        db.log(lead_id, "release_waiting_for_hosting_choice", {})
        return
    release(cfg, db, lead_id)


def release(cfg: Config, db: DB, lead_id: int, hosting: str | None = None) -> str:
    lead = db.lead(lead_id)
    inv = db.invoice_for_lead(lead_id)
    if not inv or inv["status"] != "paid":
        raise PermissionError(f"Lead {lead_id} has no paid invoice; refusing to release.")
    if hosting:
        db.set_hosting(lead_id, hosting)
    choice = db.lead(lead_id)["hosting_choice"]
    if choice not in ("host", "transfer"):
        raise ValueError(f"Lead {lead_id} hasn't picked hosting or transfer yet. Pass --hosting host|transfer.")

    base = cfg.data_dir / "sites" / lead["token"]
    shutil.make_archive(str(base / "site"), "zip", base / "release")
    L, b, p = links(cfg, lead["token"]), cfg["business"], cfg["pricing"]
    if choice == "host":
        billing.start_hosting_subscription(cfg, db, lead_id)
        plan = (f"You chose hosting & maintenance at {terms.money(cfg, p['hosting_monthly_cents'])}/month. Stripe will "
                f"email that invoice each month. We'll keep the site online, secure and backed up, and handle fixes "
                f"and small updates; just reply to this email. A copy of your files is here anytime:\n{L['download']}\n")
    else:
        plan = (f"You chose the free transfer. Download all of your site's files here:\n{L['download']}\n\n"
                f"We'll keep it online at the link above for {p['transfer_grace_days']} days so you can move it. "
                f"As agreed, maintenance and updates aren't included after the transfer, and any future fixes or "
                f"changes would be quoted separately.\n")
    body = (f"Hi {lead['name']} team,\n\nThanks for your payment! Your website is live:\n{L['live']}\n\n{plan}\n"
            f"Terms: {L['terms']}\n\n"
            f"One favor: if you're happy with the site, a short Google review or a sentence I can quote would help my "
            f"small business a lot.\n\n{b['sender_name']}, {b['name']}\n{b['physical_address']}\n")
    mid = db.add_message(lead_id=lead_id, direction="out", kind="release", subject="Your new website is live",
                         body=body, to_addr=lead["email"], status="approved")
    db.set_stage(lead_id, "released")
    db.conn.execute("UPDATE leads SET released_at=? WHERE id=?", (now(), lead_id)); db.conn.commit()
    # Transactional mail to a paying customer: send right away.
    em = mailer.build(cfg, lead["email"], "Your new website is live", body)
    mailer.send(cfg, em)
    db.set_message_status(mid, "sent")
    return L["live"]
