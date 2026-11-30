"""Command line. Run `python -m pipeline.cli --help`."""
from __future__ import annotations

import argparse
import json
import sys

from . import billing, delivery, leads, outreach, replies, terms
from .config import load_config
from .db import DB


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pipeline")
    ap.add_argument("--config")
    ap.add_argument("--data-dir")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("find", help="search Google Places for businesses without a website")
    p = sub.add_parser("import-contacts", help="attach emails from a CSV (place_id or id, email)"); p.add_argument("csv")
    p = sub.add_parser("call-list", help="export leads with no email for manual follow-up"); p.add_argument("out")
    sub.add_parser("pitch", help="draft pitch emails + decks for new leads")
    sub.add_parser("followups", help="draft one follow-up for leads who haven't replied")
    sub.add_parser("pending", help="show everything waiting on you")
    p = sub.add_parser("approve", help="approve queued emails"); p.add_argument("ids", nargs="*", type=int); p.add_argument("--reject", action="store_true")
    sub.add_parser("send", help="send approved emails (compliance-checked, daily cap)")
    sub.add_parser("replies", help="read inbox, classify replies, act on them")
    p = sub.add_parser("send-invoice", help="send a pending invoice"); p.add_argument("invoice_id", type=int)
    p = sub.add_parser("mark-paid", help="dry run: simulate Stripe invoice.paid"); p.add_argument("stripe_invoice_id")
    p = sub.add_parser("release", help="release a paid site to its owner"); p.add_argument("lead_id", type=int)
    p.add_argument("--hosting", choices=["host", "transfer"], help="owner's choice, if not already captured from a reply")
    p = sub.add_parser("set-hosting", help="record the owner's hosting choice"); p.add_argument("lead_id", type=int)
    p.add_argument("choice", choices=["host", "transfer", "undecided"])
    sub.add_parser("terms", help="print the service terms")
    p = sub.add_parser("branding-invoice", help="create a branding package invoice for a lead"); p.add_argument("lead_id", type=int)
    sub.add_parser("run", help="one full cycle: find, pitch, send, replies, followups")
    sub.add_parser("status")
    sub.add_parser("check-live", help="list what's missing before turning dry_run off")
    p = sub.add_parser("serve"); p.add_argument("--port", type=int, default=5000)
    a = ap.parse_args(argv)

    cfg = load_config(a.config, a.data_dir)
    db = DB(cfg.data_dir / "pipeline.db")
    if not cfg.dry_run and a.cmd not in ("check-live", "status", "pending"):
        probs = cfg.validate_for_live()
        if probs:
            sys.exit("Not ready for live mode:\n- " + "\n- ".join(probs))
    out = lambda x: print(json.dumps(x, indent=2, default=str))

    if a.cmd == "find":
        ids = leads.find_leads(cfg, db); out({"new_leads": len(ids), "no_email": len(db.leads("no_contact"))})
    elif a.cmd == "import-contacts":
        out({"updated": leads.import_contacts(db, a.csv)})
    elif a.cmd == "call-list":
        out({"written": leads.export_call_list(db, a.out)})
    elif a.cmd == "pitch":
        out({"drafted": [m for l in db.leads("found") if (m := outreach.compose_pitch(cfg, db, l["id"]))]})
    elif a.cmd == "followups":
        out({"drafted": outreach.compose_followups(cfg, db)})
    elif a.cmd == "pending":
        out({"emails": [dict(id=m["id"], kind=m["kind"], to=m["to_addr"], subject=m["subject"]) for m in db.messages("pending_approval")],
             "invoices": [dict(r) for r in db.conn.execute("SELECT id, lead_id, kind, amount_cents FROM invoices WHERE status='pending_approval'")],
             "releases": [dict(id=l["id"], name=l["name"], hosting=l["hosting_choice"]) for l in db.leads("paid")]})
    elif a.cmd == "approve":
        out({"updated": outreach.approve(db, a.ids or None, reject=a.reject)})
    elif a.cmd == "send":
        out(outreach.send_approved(cfg, db))
    elif a.cmd == "replies":
        out(replies.process_replies(cfg, db))
    elif a.cmd == "send-invoice":
        out({"url": billing.send_invoice(cfg, db, a.invoice_id)})
    elif a.cmd == "mark-paid":
        if not cfg.dry_run:
            sys.exit("mark-paid is dry-run only; real payments arrive via the Stripe webhook.")
        out({"lead": billing.mark_paid(cfg, db, a.stripe_invoice_id)})
    elif a.cmd == "release":
        out({"live": delivery.release(cfg, db, a.lead_id, hosting=a.hosting)})
    elif a.cmd == "set-hosting":
        db.set_hosting(a.lead_id, a.choice); out({"lead": a.lead_id, "hosting": a.choice})
    elif a.cmd == "branding-invoice":
        out({"invoice": billing.create_branding_invoice(cfg, db, a.lead_id)})
    elif a.cmd == "terms":
        print(terms.terms_text(cfg))
    elif a.cmd == "run":
        found = leads.find_leads(cfg, db)
        drafted = [m for l in db.leads("found") if (m := outreach.compose_pitch(cfg, db, l["id"]))]
        sent = outreach.send_approved(cfg, db)
        rep = replies.process_replies(cfg, db)
        fu = outreach.compose_followups(cfg, db)
        sent2 = outreach.send_approved(cfg, db)
        out({"found": len(found), "drafted": len(drafted), "sent": sent["sent"] + sent2["sent"], "replies": rep,
             "followups_drafted": len(fu), "waiting_on_you": len(db.messages("pending_approval"))})
    elif a.cmd == "status":
        out({r[0]: r[1] for r in db.conn.execute("SELECT stage, COUNT(*) FROM leads GROUP BY stage")} | {"dry_run": cfg.dry_run})
    elif a.cmd == "check-live":
        probs = cfg.validate_for_live(); out({"ready": not probs, "missing": probs})
    elif a.cmd == "serve":
        from .server import create_app
        create_app(cfg, db).run(port=a.port)


if __name__ == "__main__":
    main()
