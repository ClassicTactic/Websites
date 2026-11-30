"""Step 3: read replies, classify with Claude, and move each lead forward."""
from __future__ import annotations

from . import ai, billing, mailer, terms
from .config import Config
from .db import DB
from .outreach import links
from .render import build_site


ACTIVE = {"interested", "site_built", "invoiced", "paid", "released"}


def _match_lead(db: DB, msg: dict):
    if msg.get("in_reply_to"):
        row = db.conn.execute("SELECT lead_id FROM messages WHERE message_id=?", (msg["in_reply_to"].strip(),)).fetchone()
        if row:
            return db.lead(row["lead_id"])
    return db.lead_by_email(msg.get("from", ""))


def process_replies(cfg: Config, db: DB) -> list[dict]:
    results = []
    for msg in mailer.fetch_unread(cfg):
        lead = _match_lead(db, msg)
        if not lead:
            db.log(None, "unmatched_reply", {"from": msg.get("from"), "subject": msg.get("subject")})
            continue
        last = db.conn.execute("SELECT body FROM messages WHERE lead_id=? AND direction='out' AND status='sent' "
                               "ORDER BY id DESC LIMIT 1", (lead["id"],)).fetchone()
        c = ai.classify_reply(cfg, lead["name"], msg["body"], last["body"] if last else "")
        db.add_message(lead_id=lead["id"], direction="in", kind="reply", subject=msg.get("subject"),
                       body=msg["body"], to_addr=cfg["business"]["sender_email"], message_id=msg.get("message_id"),
                       status="received", classification=c.model_dump_json())
        db.merge_details(lead["id"], {"owner_name": c.owner_name, "services": c.services,
                                      "hours": c.hours, "requests": c.requests})
        if c.hosting_choice != "undecided":
            db.set_hosting(lead["id"], c.hosting_choice)
        action = handle(cfg, db, lead["id"], c)
        results.append({"lead": lead["name"], "intent": c.intent, "action": action})
    return results


def handle(cfg: Config, db: DB, lead_id: int, c: ai.ReplyClassification) -> str:
    lead = db.lead(lead_id)
    if c.intent == "unsubscribe":
        db.suppress(lead["email"], "replied unsubscribe")
        return "suppressed"
    if c.intent == "not_interested":
        db.set_stage(lead_id, "declined")
        db.suppress(lead["email"], "declined")  # never re-pitch someone who said no
        return "declined"
    if c.intent == "out_of_office":
        return "ignored (auto-reply)"
    if lead["stage"] in ACTIVE:
        if c.wants_branding and terms.branding_enabled(cfg):
            billing.create_branding_invoice(cfg, db, lead_id)
        # Already a customer: never rebuild or re-invoice from a reply. Draft an answer for Dani.
        db.add_message(lead_id=lead_id, direction="out", kind="reply", subject=f"Re: your website, {lead['name']}",
                       body=c.suggested_reply + f"\n\n{cfg['business']['sender_name']}", to_addr=lead["email"],
                       status="pending_approval")
        return f"customer reply (hosting: {lead['hosting_choice']}); draft queued for your approval"
    if c.intent == "interested":
        db.set_stage(lead_id, "interested")
        build_site(cfg, db, lead_id)
        inv_id = billing.create_invoice(cfg, db, lead_id)
        if c.wants_branding and terms.branding_enabled(cfg):
            billing.create_branding_invoice(cfg, db, lead_id)
        L = links(cfg, lead["token"])
        opts = terms.options(cfg)
        body = (f"{'Hi ' + c.owner_name if c.owner_name else 'Hi'},\n\nGreat to hear from you! Here's a private preview "
                f"of your new site:\n{L['preview']}\n\nTell me anything you'd like changed (photos, services, hours). "
                f"I'm also sending a separate invoice for the {terms.money(cfg, cfg['pricing']['setup_fee_cents'])} build "
                f"from Stripe. As soon as it's paid, the site goes live.\n\n"
                f"Once it's live, you pick how it's run. Just reply with 1 or 2:\n"
                f"1. {opts['host']}\n2. {opts['transfer']}\n\n"
                + (f"No logo or branding yet? {terms.branding_offer(cfg)} Just say so and I'll send the details. "
                   f"Brand ownership works a bit differently from the website, so please read that part of the terms.\n\n"
                   if terms.branding_enabled(cfg) and not c.wants_branding else "")
                + (f"You mentioned branding, so I'll also send a separate invoice for the branding package "
                   f"({terms.money(cfg, cfg['branding']['package_fee_cents'])}). Please read the brand ownership "
                   f"section of the terms first.\n\n" if terms.branding_enabled(cfg) and c.wants_branding else "")
                + f"Full terms, including how hosting fee changes and brand ownership work: {L['terms']}\n\n{cfg['business']['sender_name']}")
        db.add_message(lead_id=lead_id, direction="out", kind="reply", subject=f"Your website preview, {lead['name']}",
                       body=body, to_addr=lead["email"],
                       status="pending_approval" if cfg.approval("outbound_email") else "approved")
        return f"site built, invoice #{inv_id} created, preview email queued"
    # question / other: never auto-answer. Draft for Dani to review.
    db.set_stage(lead_id, "replied")
    db.add_message(lead_id=lead_id, direction="out", kind="reply", subject=f"Re: website for {lead['name']}",
                   body=c.suggested_reply + f"\n\n{cfg['business']['sender_name']}", to_addr=lead["email"],
                   status="pending_approval")
    return "draft reply queued for your approval"
