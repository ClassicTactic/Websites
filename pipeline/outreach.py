"""Step 2: compliant cold outreach with a pitch deck link, behind an approval gate.

CAN-SPAM checklist enforced here: accurate From/Reply-To, non-deceptive subject, physical postal address,
working opt-out (link + reply), opt-outs honored immediately and permanently (suppression list).
Email only. This system never auto-calls or auto-texts (TCPA).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import ai, mailer
from .config import Config
from .db import DB
from .render import build_deck

FOOTER = """
--
{sender_name}, {biz_name}
{address}

You're getting this one-time note because {lead_name} is listed on Google Maps without a website.
Don't want to hear from me? Unsubscribe: {unsub_url} (or just reply "stop").
"""


def links(cfg: Config, token: str) -> dict[str, str]:
    base = cfg["business"]["public_base_url"].rstrip("/")
    return {"deck": f"{base}/deck/{token}", "unsub": f"{base}/u/{token}",
            "preview": f"{base}/preview/{token}", "download": f"{base}/download/{token}",
            "terms": f"{base}/terms", "live": f"{base}/s/{token}/"}


def compose_pitch(cfg: Config, db: DB, lead_id: int) -> int | None:
    lead = dict(db.lead(lead_id))
    if not lead["email"] or db.is_suppressed(lead["email"]):
        return None
    if db.messages(lead_id=lead_id):
        return None  # already pitched
    build_deck(cfg, db, lead_id)
    op = ai.write_pitch_opener(cfg, lead)
    b = cfg["business"]
    L = links(cfg, lead["token"])
    body = (f"Hi {lead['name']} team,\n\n{op.opener}\n\n"
            f"I build simple, fast websites for local businesses, and I put together a short look at what "
            f"one could do for you, including a first draft of your homepage:\n{L['deck']}\n\n"
            f"If it's interesting, just reply and I'll send a private preview. No pressure either way.\n"
            + FOOTER.format(sender_name=b["sender_name"], biz_name=b["name"], address=b["physical_address"] or "[ADDRESS]",
                            lead_name=lead["name"], unsub_url=L["unsub"]))
    mid = db.add_message(lead_id=lead_id, direction="out", kind="pitch", subject=op.subject, body=body,
                         to_addr=lead["email"], status="pending_approval" if cfg.approval("outbound_email") else "approved")
    db.set_stage(lead_id, "queued")
    return mid


def compose_followups(cfg: Config, db: DB) -> list[int]:
    o = cfg["outreach"]
    cutoff = datetime.now(timezone.utc) - timedelta(days=o["followup_after_days"])
    out = []
    for lead in db.leads("contacted"):
        msgs = db.messages(lead_id=lead["id"])
        sent = [m for m in msgs if m["direction"] == "out" and m["status"] == "sent"]
        if len(sent) > o["max_followups"] or any(m["direction"] == "in" for m in msgs):
            continue
        if any(m["status"] in ("pending_approval", "approved") for m in msgs):
            continue
        if datetime.fromisoformat(sent[-1]["sent_at"]) > cutoff:
            continue
        b, L = cfg["business"], links(cfg, lead["token"])
        body = (f"Hi again,\n\nJust bumping my note about a website for {lead['name']}. Here's the short deck: {L['deck']}\n\n"
                f"If now's not the time, no worries, and this is the last you'll hear from me.\n"
                + FOOTER.format(sender_name=b["sender_name"], biz_name=b["name"], address=b["physical_address"] or "[ADDRESS]",
                                lead_name=lead["name"], unsub_url=L["unsub"]))
        out.append(db.add_message(lead_id=lead["id"], direction="out", kind="followup",
                                  subject=f"Re: {sent[0]['subject']}", body=body, to_addr=lead["email"],
                                  status="pending_approval" if cfg.approval("outbound_email") else "approved"))
    return out


def compliance_problems(cfg: Config, db: DB, msg) -> list[str]:
    p = []
    if db.is_suppressed(msg["to_addr"]):
        p.append("recipient is on the suppression list")
    lead = db.lead(msg["lead_id"])
    if lead["stage"] in ("unsubscribed", "declined"):
        p.append(f"lead stage is {lead['stage']}")
    if msg["kind"] in ("pitch", "followup"):
        if not cfg["business"].get("physical_address") and not cfg.dry_run:
            p.append("no physical address configured")
        if "/u/" not in msg["body"]:
            p.append("no unsubscribe link in body")
    return p


def send_approved(cfg: Config, db: DB) -> dict:
    cap = cfg["outreach"]["daily_send_cap"]
    sent, blocked = 0, []
    for m in db.messages(status="approved"):
        if m["direction"] != "out":
            continue
        if db.sent_today() >= cap:
            break
        probs = compliance_problems(cfg, db, m)
        if probs:
            db.set_message_status(m["id"], "rejected")
            db.log(m["lead_id"], "send_blocked", {"message": m["id"], "why": probs})
            blocked.append((m["id"], probs))
            continue
        lead = db.lead(m["lead_id"])
        unsub = links(cfg, lead["token"])["unsub"] if m["kind"] in ("pitch", "followup") else None
        prior = db.conn.execute("SELECT message_id FROM messages WHERE lead_id=? AND message_id IS NOT NULL "
                                "ORDER BY id DESC LIMIT 1", (m["lead_id"],)).fetchone()
        em = mailer.build(cfg, m["to_addr"], m["subject"], m["body"], unsubscribe_url=unsub,
                          in_reply_to=prior["message_id"] if prior else None)
        mailer.send(cfg, em)
        db.conn.execute("UPDATE messages SET message_id=? WHERE id=?", (em["Message-ID"], m["id"]))
        db.set_message_status(m["id"], "sent")
        if lead["stage"] == "queued":
            db.set_stage(lead["id"], "contacted")
        sent += 1
    return {"sent": sent, "blocked": blocked}


def approve(db: DB, ids: list[int] | None = None, reject: bool = False) -> int:
    rows = db.messages(status="pending_approval")
    n = 0
    for m in rows:
        if ids is None or m["id"] in ids:
            db.set_message_status(m["id"], "rejected" if reject else "approved")
            n += 1
    return n
