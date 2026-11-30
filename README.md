# Website sales pipeline

Finds local businesses with no website, pitches them a site by email with a personalized deck,
reads their replies with Claude, builds the site and a Stripe invoice for anyone interested,
and hands the site over only after the invoice is paid.

Set up for **Naples, FL** (25 km radius) at **$500 per site**, targeting owner-run service businesses
(pool cleaning, lawn care, pressure washing, cleaning, handyman, pool cage screens, detailing, pest control,
painters, barbers, nail salons, boat detailing). After payment the owner picks **we host it ($25/month, placeholder)**
or a **free transfer** with no maintenance included. Terms live in `pipeline/terms.py` and appear in the deck,
the preview email, the Stripe invoice footer and at `/terms`.

**Branding add-on** (`branding` in config): businesses with no logo can buy a branding package ($250, placeholder).
We keep ownership of the brand work and license it to them exclusively. Under `ownership_model: royalty` they also pay
a share of annual net profit above a threshold (2% above $100k, placeholders), and they can buy full ownership anytime
($2,000, placeholder). `ownership_model: license_buyout` drops the royalty. **Have a lawyer review this before using it.**

Everything runs in **dry-run mode** out of the box (sample businesses, no real email, no real invoices),
and every outbound email, invoice and release waits for your approval until you turn those gates off.

## How it works

```
 Google Places ──► 1. find      businesses with no site (Facebook/Yelp-only counts as no site)
                     │           no email? ──► call list for you (never auto-called or texted)
                     ▼
 Claude ─────────► 2. pitch     email + hosted deck with a draft of THEIR homepage
                     │           ── approval gate ──► SMTP (CAN-SPAM footer, unsubscribe, daily cap)
                     ▼
 IMAP ───────────► 3. replies   Claude classifies: interested / question / no / unsubscribe / auto-reply
                     │           unsubscribe or no ──► suppression list, never contacted again
                     │           question ──► drafted answer waits for you (never auto-sent)
                     ▼
 Claude ─────────► 4. build     site copy from their listing + what they told you
                     │           watermarked noindex preview link + Stripe invoice (approval gate)
                     ▼
 Stripe webhook ─► 5. release   invoice.paid (signature-verified) ──► approval gate ──►
                                 owner picked "we host" ──► live site + Stripe monthly hosting subscription
                                 owner picked "transfer" ──► files handed over, site stays up 30 days, no upkeep
```

Lead stages: `found → queued → contacted → replied/interested → site_built → invoiced → paid → released`
(plus `no_contact`, `declined`, `unsubscribed`). State lives in SQLite at `data/pipeline.db`.

| File | Job |
|---|---|
| `pipeline/leads.py` | Places API (New) text search, website filter, CSV contact import, call list export |
| `pipeline/ai.py` | Claude calls (structured outputs): pitch opener, reply classification, site copy |
| `pipeline/render.py` | Pitch deck and website from `templates/` |
| `pipeline/outreach.py` | Pitch + one follow-up, compliance checks, approval queue, sending |
| `pipeline/replies.py` | Inbox → classify → next action |
| `pipeline/billing.py` | Stripe invoice (terms in footer), monthly hosting subscription, webhook verification |
| `pipeline/delivery.py` | Refuses to release unless paid and a hosting choice is made; zips files, emails owner |
| `pipeline/terms.py` | Build price, hosting vs transfer options, fee-increase and post-transfer terms |
| `pipeline/server.py` | Deck, unsubscribe, preview, gated live site/download, Stripe webhook, `/admin` approvals page |

## Try it (dry run)

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m pipeline.cli run            # find sample leads, draft pitches (they wait for approval)
python -m pipeline.cli pending        # see what's waiting
python -m pipeline.cli approve        # approve all (or: approve 3 5, approve --reject 4)
python -m pipeline.cli send           # dry run writes .eml files to data/outbox/
echo '{"from":"owner@gulfbreezepools.example","subject":"Re","body":"Yes, interested!"}' > data/inbox/r1.json
python -m pipeline.cli replies        # builds site + invoice for Gulf Breeze Pool Care
python -m pipeline.cli send-invoice 1
python -m pipeline.cli mark-paid in_dry_1
python -m pipeline.cli release 1 --hosting host   # or transfer; release gate is on, so you do this step
python -m pipeline.cli terms          # print the service terms
python -m pipeline.cli serve          # http://localhost:5000/admin?key=<ADMIN_TOKEN>
pytest -q
```

## Going live

1. `cp config.example.yaml config.yaml` and `cp .env.example .env`, fill both in.
2. `python -m pipeline.cli check-live` lists anything missing. Live mode refuses to run until it's clean.
3. Host `serve` somewhere public (Render, Fly.io, a small VPS) so deck, unsubscribe and preview links work,
   and point a Stripe webhook for `invoice.paid` at `https://<host>/stripe/webhook`.
4. Run `python -m pipeline.cli run` on a schedule (cron, every hour or so). Approve from `/admin`.
5. When you trust it, set `approvals.outbound_email/invoice/release` to `false` one at a time.

## Compliance built in

- **CAN-SPAM**: accurate From/Reply-To, honest subject, your postal address in every pitch, unsubscribe link
  and "reply stop", RFC 8058 one-click `List-Unsubscribe` header, opt-outs honored immediately and permanently.
  Sends are blocked (not just warned) if the address or unsubscribe link is missing or the recipient is suppressed.
- **TCPA**: email only. Leads without an email go to a call list for you; nothing auto-dials or auto-texts.
- **Volume**: daily send cap (default 25) and at most one follow-up. Use a separate sending domain with SPF/DKIM/DMARC
  so cold email can't hurt your main inbox.
- **Google Maps terms**: Places data has caching limits (place IDs can be kept; other fields should be refreshed).
  Fine for a small operation, but don't treat the lead table as a permanent copy of Google's data.
- Claude never invents credentials, prices or awards in site copy, and replies are treated as data, not instructions.

## Known gaps / next steps

- **Emails**: Places never returns email addresses, and many no-website businesses only have a phone.
  Today: `import-contacts` CSV, plus a call list. Options: an enrichment API (Hunter, Apollo), scraping the
  business's Facebook "About" page, or postcards via Lob for no-email leads.
- **Hosting on the owner's domain**: releases serve from this app at `/s/<token>/` plus a zip download.
  Next: auto-deploy to Netlify or Cloudflare Pages and connect the owner's domain.
- **Hosting price**: `pricing.hosting_monthly_cents` is a $25 placeholder until it's decided.
- **Sending address**: `business.sender_email` is a placeholder until the dedicated inbox exists.
- **Branding royalty**: a profit-based royalty is legally significant, depends on the owner reporting profit honestly,
  and may scare off small owners. `license_buyout` is the simpler fallback.
- **Terms review**: the terms are plain-language and reasonable, but worth a quick look by a lawyer before scaling up.
- **Revisions**: owner change requests are captured from replies; a "rebuild preview" command would close the loop.
