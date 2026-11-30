"""Public web endpoints (deck, unsubscribe, preview, gated delivery, Stripe webhook) and a small admin page."""
from __future__ import annotations

import hmac

from flask import Flask, abort, redirect, render_template_string, request, send_file

from datetime import datetime, timedelta, timezone

from . import billing, delivery, outreach, terms
from .config import Config
from .db import DB

VISIBLE_PREVIEW = {"site_built", "invoiced", "paid", "released"}

ADMIN = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>Pipeline admin</title><style>body{font-family:system-ui;margin:20px;max-width:1000px}
pre{white-space:pre-wrap;background:#f5f5f5;padding:10px;border-radius:6px}.m{border:1px solid #ddd;border-radius:8px;padding:12px;margin:12px 0}
button{padding:6px 12px;margin-right:6px}</style>
<h1>Waiting on you</h1>
<h2>Emails ({{ msgs|length }})</h2>
{% for m in msgs %}<div class=m><b>#{{ m.id }} {{ m.kind }}</b> to {{ m.to_addr }}<br><b>{{ m.subject }}</b><pre>{{ m.body }}</pre>
<form method=post action="/admin/msg/{{ m.id }}?key={{ key }}"><button name=a value=approve>Approve</button><button name=a value=reject>Reject</button></form></div>{% endfor %}
<h2>Invoices ({{ invs|length }})</h2>
{% for i in invs %}<div class=m>#{{ i.id }} {{ i.kind }} · {{ i.name }}: {{ "%.2f"|format(i.amount_cents/100) }} {{ i.currency|upper }}
<form method=post action="/admin/invoice/{{ i.id }}?key={{ key }}"><button>Send invoice</button></form></div>{% endfor %}
<h2>Paid, waiting for release ({{ rel|length }})</h2>
{% for l in rel %}<div class=m>{{ l.name }} <a href="/preview/{{ l.token }}">preview</a> · owner's choice: <b>{{ l.hosting_choice }}</b>
<form method=post action="/admin/release/{{ l.id }}?key={{ key }}"><select name=hosting>
<option value=host {{ "selected" if l.hosting_choice=="host" }}>We host (monthly)</option>
<option value=transfer {{ "selected" if l.hosting_choice=="transfer" }}>Free transfer</option></select>
<button>Release site</button></form></div>{% endfor %}
<h2>Pipeline</h2><ul>{% for s,n in counts %}<li>{{ s }}: {{ n }}</li>{% endfor %}</ul>
"""


def create_app(cfg: Config, db: DB) -> Flask:
    app = Flask(__name__)

    def lead_or_404(token):
        lead = db.lead_by_token(token)
        if not lead:
            abort(404)
        return lead

    def require_admin():
        key = request.args.get("key", "")
        expected = cfg.env("ADMIN_TOKEN") or ""
        if not expected or (expected == "change-me" and not cfg.dry_run):
            abort(403)  # set a real ADMIN_TOKEN before going live
        if not hmac.compare_digest(key, expected):
            abort(403)
        return key

    @app.get("/terms")
    def terms_page():
        items = "".join(f"<li>{t}</li>" for t in terms.terms_list(cfg))
        b = cfg["business"]
        return (f"<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'><title>Terms</title>"
                f"<body style='font-family:system-ui;max-width:720px;margin:40px auto;padding:0 16px;line-height:1.6'>"
                f"<h1>Website service terms</h1><ul>{items}</ul><p>{b['name']} · {b['physical_address']}</p>")

    @app.get("/deck/<token>")
    def deck(token):
        lead = lead_or_404(token)
        path = cfg.data_dir / "decks" / f"{lead['token']}.html"
        if not path.exists():
            abort(404)
        db.log(lead["id"], "deck_viewed", {})
        return send_file(path)

    @app.route("/u/<token>", methods=["GET", "POST"])
    def unsubscribe(token):
        lead = lead_or_404(token)
        if lead["email"]:
            db.suppress(lead["email"], "unsubscribe link")
        return "<p>You're unsubscribed and won't hear from us again. Sorry for the bother.</p>"

    @app.get("/preview/<token>")
    def preview(token):
        lead = lead_or_404(token)
        if lead["stage"] not in VISIBLE_PREVIEW:
            abort(404)
        return send_file(cfg.data_dir / "sites" / lead["token"] / "preview" / "index.html")

    @app.get("/s/<token>/")
    def live_site(token):
        lead = lead_or_404(token)
        if lead["stage"] != "released":
            return "This site is not available yet.", 402  # Payment Required
        if lead["hosting_choice"] == "transfer" and lead["released_at"]:
            grace = timedelta(days=cfg["pricing"]["transfer_grace_days"])
            if datetime.now(timezone.utc) > datetime.fromisoformat(lead["released_at"]) + grace:
                return "This site has been transferred to its owner.", 410
        return send_file(cfg.data_dir / "sites" / lead["token"] / "release" / "index.html")

    @app.get("/download/<token>")
    def download(token):
        lead = lead_or_404(token)
        if lead["stage"] != "released":
            return "Available after payment.", 402
        return send_file(cfg.data_dir / "sites" / lead["token"] / "site.zip", as_attachment=True,
                         download_name=f"{lead['name']} website.zip")

    @app.post("/stripe/webhook")
    def stripe_webhook():
        try:
            event = billing.parse_webhook(cfg, request.get_data(), request.headers.get("Stripe-Signature"))
        except Exception:
            abort(400)
        if event["type"] == "invoice.paid":
            billing.mark_paid(cfg, db, event["data"]["object"]["id"])
        return {"ok": True}

    @app.get("/dev/pay/<sid>")
    def dev_pay(sid):
        if not cfg.dry_run:
            abort(404)
        billing.mark_paid(cfg, db, sid)
        return "<p>Dry run: invoice marked paid.</p>"

    @app.get("/admin")
    def admin():
        key = require_admin()
        msgs = db.messages(status="pending_approval")
        invs = db.conn.execute("SELECT i.*, l.name FROM invoices i JOIN leads l ON l.id=i.lead_id "
                               "WHERE i.status='pending_approval'").fetchall()
        rel = db.leads("paid")
        counts = db.conn.execute("SELECT stage, COUNT(*) FROM leads GROUP BY stage").fetchall()
        return render_template_string(ADMIN, msgs=msgs, invs=invs, rel=rel, counts=counts, key=key)

    @app.post("/admin/msg/<int:mid>")
    def admin_msg(mid):
        key = require_admin()
        outreach.approve(db, [mid], reject=request.form.get("a") == "reject")
        outreach.send_approved(cfg, db)
        return redirect(f"/admin?key={key}")

    @app.post("/admin/invoice/<int:iid>")
    def admin_invoice(iid):
        key = require_admin()
        billing.send_invoice(cfg, db, iid)
        return redirect(f"/admin?key={key}")

    @app.post("/admin/release/<int:lid>")
    def admin_release(lid):
        key = require_admin()
        delivery.release(cfg, db, lid, hosting=request.form.get("hosting"))
        return redirect(f"/admin?key={key}")

    return app
