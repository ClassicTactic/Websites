import json
import os

import pytest

from pipeline import billing, delivery, leads, outreach, replies
from pipeline.config import load_config
from pipeline.db import DB
from pipeline.server import create_app


@pytest.fixture
def env(tmp_path):
    os.environ["ADMIN_TOKEN"] = "test-admin"
    cfg = load_config(None, tmp_path)  # config.example.yaml: dry_run on, every approval gate on
    cfg.raw["business"]["physical_address"] = "123 Test St, Springfield"
    db = DB(tmp_path / "t.db")
    return cfg, db


def inbox(cfg, name, **msg):
    d = cfg.data_dir / "inbox"; d.mkdir(exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps(msg))


def test_lead_filtering(env):
    cfg, db = env
    leads.find_leads(cfg, db)
    names = {l["name"] for l in db.leads()}
    assert "DrainPros Inc" not in names            # has a real website
    assert "Shear Magic Hair Studio" in names      # only a Facebook page: still a lead
    assert "Joe's Auto Repair" not in names        # under min_reviews
    assert db.lead_by_email("x@x") is None
    assert {l["name"] for l in db.leads("no_contact")} == {"Green Acres Landscaping"}


def test_full_pipeline(env):
    cfg, db = env
    leads.find_leads(cfg, db)
    drafted = [outreach.compose_pitch(cfg, db, l["id"]) for l in db.leads("found")]
    assert len(drafted) == 3

    # Approval gate: nothing goes out until approved.
    assert outreach.send_approved(cfg, db)["sent"] == 0
    m = db.messages("pending_approval")[0]
    assert "/u/" in m["body"] and "123 Test St" in m["body"]
    outreach.approve(db)
    assert outreach.send_approved(cfg, db)["sent"] == 3
    eml = next((cfg.data_dir / "outbox").glob("*.eml")).read_text()
    assert "List-Unsubscribe:" in eml

    gulf = db.lead_by_email("owner@gulfbreezepools.example")
    salon = db.lead_by_email("shearmagic@mail.example")
    bakery = db.lead_by_email("hello@sunrisepw.example")
    inbox(cfg, "1", **{"from": gulf["email"], "subject": "Re", "body": "Yes, I'm interested! We do weekly pool service and green-to-clean."})
    inbox(cfg, "2", **{"from": salon["email"], "subject": "Re", "body": "Please remove me from your list."})
    inbox(cfg, "3", **{"from": bakery["email"], "subject": "Re", "body": "Do you also do online ordering?"})
    res = {r["lead"]: r["intent"] for r in replies.process_replies(cfg, db)}
    assert res == {"Gulf Breeze Pool Care": "interested", "Shear Magic Hair Studio": "unsubscribe",
                   "Sunrise Pressure Washing": "question"}

    # Unsubscribe is honored everywhere.
    assert db.is_suppressed(salon["email"]) and db.lead(salon["id"])["stage"] == "unsubscribed"
    db.add_message(lead_id=salon["id"], direction="out", kind="followup", subject="x", body="/u/ x",
                   to_addr=salon["email"], status="approved")
    assert outreach.send_approved(cfg, db)["blocked"]

    # Interested lead: site built + invoice waiting for approval.
    assert db.lead(gulf["id"])["stage"] == "site_built"
    inv = db.invoice_for_lead(gulf["id"])
    assert inv["status"] == "pending_approval"
    billing.send_invoice(cfg, db, inv["id"])
    sid = db.invoice_for_lead(gulf["id"])["stripe_invoice_id"]

    app = create_app(cfg, db).test_client()
    tok = gulf["token"]
    assert app.get(f"/preview/{tok}").status_code == 200
    assert b"PREVIEW" in app.get(f"/preview/{tok}").data
    assert app.get(f"/s/{tok}/").status_code == 402          # not paid: no live site
    assert app.get(f"/download/{tok}").status_code == 402
    with pytest.raises(PermissionError):
        delivery.release(cfg, db, gulf["id"])               # can't release unpaid

    # Terms are on the invoice-side pages and the preview email offers both options.
    t = app.get("/terms").data.decode()
    assert "raise the monthly hosting fee" in t and "new work" in t and "$500" in t
    preview_mail = [m for m in db.messages("pending_approval") if m["lead_id"] == gulf["id"]][0]["body"]
    assert "$25/month" in preview_mail and "Free transfer" in preview_mail

    billing.mark_paid(cfg, db, sid)
    assert db.lead(gulf["id"])["stage"] == "paid"           # release gate holds it
    with pytest.raises(ValueError):
        delivery.release(cfg, db, gulf["id"])               # owner hasn't chosen host vs transfer
    # Owner replies "1" (we host). Must NOT rebuild the site or re-invoice.
    inbox(cfg, "4", **{"from": gulf["email"], "subject": "Re", "body": "1 please, you host it"})
    r = replies.process_replies(cfg, db)[0]
    assert "draft queued" in r["action"] and db.lead(gulf["id"])["stage"] == "paid"
    assert db.lead(gulf["id"])["hosting_choice"] == "host"
    delivery.release(cfg, db, gulf["id"])
    assert db.conn.execute("SELECT COUNT(*) FROM subscriptions WHERE lead_id=?", (gulf["id"],)).fetchone()[0] == 1
    r = app.get(f"/s/{tok}/")
    assert r.status_code == 200 and b"PREVIEW" not in r.data
    assert app.get(f"/download/{tok}").status_code == 200

    # Bakery question: a draft reply waits for Dani, never auto-sent.
    assert any(m["lead_id"] == bakery["id"] for m in db.messages("pending_approval"))


def test_unsubscribe_link_and_admin(env):
    cfg, db = env
    leads.find_leads(cfg, db)
    lead = db.leads("found")[0]
    app = create_app(cfg, db).test_client()
    assert app.get(f"/u/{lead['token']}").status_code == 200
    assert db.is_suppressed(lead["email"])
    assert outreach.compose_pitch(cfg, db, lead["id"]) is None
    assert app.get("/admin").status_code == 403
    assert app.get("/admin?key=test-admin").status_code == 200


def test_unsigned_webhook_rejected(env):
    cfg, db = env
    os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    app = create_app(cfg, db).test_client()
    r = app.post("/stripe/webhook", data=b'{"type":"invoice.paid","data":{"object":{"id":"in_x"}}}')
    assert r.status_code == 400


def test_live_mode_requires_address(env):
    cfg, _ = env
    cfg.raw["business"]["physical_address"] = ""
    assert any("physical_address" in p for p in cfg.validate_for_live())


def test_config_defaults(env):
    cfg, _ = env
    assert cfg["pricing"]["setup_fee_cents"] == 50000
    assert abs(cfg["search"]["center"]["lat"] - 26.142) < 0.01      # Naples, FL
    assert all(cfg.approval(g) for g in ("outbound_email", "invoice", "release"))


def test_transfer_release_and_grace(env, monkeypatch):
    cfg, db = env
    leads.find_leads(cfg, db)
    lead = db.leads("found")[0]
    db.set_stage(lead["id"], "site_built")
    from pipeline.render import build_site
    build_site(cfg, db, lead["id"])
    inv = billing.create_invoice(cfg, db, lead["id"]); billing.send_invoice(cfg, db, inv)
    billing.mark_paid(cfg, db, db.invoice_for_lead(lead["id"])["stripe_invoice_id"])
    delivery.release(cfg, db, lead["id"], hosting="transfer")
    mail = db.messages(lead_id=lead["id"])[-1]["body"]
    assert "free transfer" in mail and "quoted separately" in mail
    assert db.conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0] == 0
    app = create_app(cfg, db).test_client()
    assert app.get(f"/s/{lead['token']}/").status_code == 200
    db.conn.execute("UPDATE leads SET released_at='2000-01-01T00:00:00+00:00' WHERE id=?", (lead["id"],)); db.conn.commit()
    assert app.get(f"/s/{lead['token']}/").status_code == 410


def test_branding_terms_and_invoice(env):
    cfg, db = env
    cfg.raw["branding"]["ownership_model"] = "royalty"
    t = "\n".join(__import__("pipeline.terms", fromlist=["x"]).terms_list(cfg))
    assert "Brand Assets" in t and "you pay us 2% of the net profit above that amount" in t and "$100,000" in t and "$2,000" in t
    leads.find_leads(cfg, db)
    lead = db.leads("found")[0]
    outreach.compose_pitch(cfg, db, lead["id"])
    assert "No logo yet?" in (cfg.data_dir / "decks" / f"{lead['token']}.html").read_text()
    inbox(cfg, "b", **{"from": lead["email"], "subject": "Re", "body": "Interested! We don't have a logo either."})
    replies.process_replies(cfg, db)
    rows = db.conn.execute("SELECT kind, status FROM invoices WHERE lead_id=? ORDER BY id", (lead["id"],)).fetchall()
    assert [tuple(r) for r in rows] == [("build", "pending_approval"), ("branding", "pending_approval")]
    # Paying the branding invoice must not release the site.
    bid = db.conn.execute("SELECT id FROM invoices WHERE kind='branding'").fetchone()["id"]
    billing.send_invoice(cfg, db, bid)
    billing.mark_paid(cfg, db, f"in_dry_{bid}")
    assert db.lead(lead["id"])["stage"] == "site_built"


def test_license_buyout_model(env):
    cfg, _ = env
    assert cfg["branding"]["ownership_model"] == "license_buyout"   # the default
    from pipeline.terms import terms_text
    t = terms_text(cfg)
    assert "royalty" not in t.lower() and "buy full ownership" in t
