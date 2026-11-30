"""Step 1: find local businesses with no real website (Google Places API, New)."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .config import ROOT, Config
from .db import DB

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join([
    "places.id", "places.displayName", "places.formattedAddress", "places.nationalPhoneNumber",
    "places.websiteUri", "places.primaryTypeDisplayName", "places.rating", "places.userRatingCount",
    "places.businessStatus", "places.googleMapsUri", "nextPageToken",
])

# A listing that only links to one of these doesn't have its own site: it's still a lead.
NOT_A_REAL_SITE = {
    "facebook.com", "m.facebook.com", "instagram.com", "yelp.com", "linktr.ee", "business.site",
    "sites.google.com", "nextdoor.com", "tiktok.com", "x.com", "twitter.com", "g.page",
}


def has_real_website(uri: str | None) -> bool:
    if not uri:
        return False
    host = (urlparse(uri).hostname or "").lower().removeprefix("www.")
    return not any(host == d or host.endswith("." + d) for d in NOT_A_REAL_SITE)


def _search_live(cfg: Config, query: str) -> list[dict]:
    s = cfg["search"]
    body = {
        "textQuery": query,
        "locationBias": {"circle": {"center": {"latitude": s["center"]["lat"], "longitude": s["center"]["lng"]},
                                    "radius": float(min(s["radius_m"], 50000))}},
        "pageSize": 20,
    }
    headers = {"X-Goog-Api-Key": cfg.env("GOOGLE_MAPS_API_KEY") or "", "X-Goog-FieldMask": FIELD_MASK}
    out: list[dict] = []
    with httpx.Client(timeout=30) as http:
        while len(out) < s.get("max_results_per_query", 20):
            r = http.post(PLACES_URL, json=body, headers=headers)
            r.raise_for_status()
            data = r.json()
            out += data.get("places", [])
            if not data.get("nextPageToken"):
                break
            body["pageToken"] = data["nextPageToken"]
    return out


def _search_fixture(query: str) -> list[dict]:
    allp = json.loads((ROOT / "fixtures" / "places_sample.json").read_text())
    return [p for p in allp if query.lower() in json.dumps(p).lower()]


def find_leads(cfg: Config, db: DB) -> list[int]:
    s = cfg["search"]
    new_ids = []
    for q in s["queries"]:
        places = _search_fixture(q) if cfg.dry_run else _search_live(cfg, q)
        for p in places:
            if p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL":
                continue
            if has_real_website(p.get("websiteUri")):
                continue
            if (p.get("userRatingCount") or 0) < s.get("min_reviews", 0):
                continue
            lid = db.upsert_lead(
                place_id=p["id"],
                name=p.get("displayName", {}).get("text"),
                category=(p.get("primaryTypeDisplayName") or {}).get("text") or q,
                address=p.get("formattedAddress"),
                phone=p.get("nationalPhoneNumber"),
                email=p.get("email"),  # Places never returns email; fixtures may, enrichment fills the rest
                rating=p.get("rating"),
                review_count=p.get("userRatingCount"),
                maps_url=p.get("googleMapsUri"),
                details=json.dumps({"social_link": p.get("websiteUri")} if p.get("websiteUri") else {}),
            )
            if lid:
                new_ids.append(lid)
                lead = db.lead(lid)
                db.log(lid, "found", {"query": q})
                if not lead["email"]:
                    db.set_stage(lid, "no_contact")
    return new_ids


def import_contacts(db: DB, csv_path: str | Path) -> int:
    """Attach emails you found (Facebook page, a call, an enrichment tool) to leads.
    CSV columns: place_id or id, email."""
    n = 0
    with open(csv_path, newline="") as f:
        for row in csv.DictReader(f):
            email = (row.get("email") or "").strip()
            if not email:
                continue
            key, val = ("place_id", row["place_id"]) if row.get("place_id") else ("id", row.get("id"))
            cur = db.conn.execute(f"UPDATE leads SET email=?, stage=CASE WHEN stage='no_contact' THEN 'found' ELSE stage END "
                                  f"WHERE {key}=?", (email, val))
            n += cur.rowcount
    db.conn.commit()
    return n


def export_call_list(db: DB, path: str | Path) -> int:
    """Leads with no email, for Dani to call or visit by hand (we never auto-dial or auto-text: TCPA)."""
    rows = db.leads("no_contact")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "place_id", "name", "category", "phone", "address", "rating", "reviews", "maps_url", "email"])
        for r in rows:
            w.writerow([r["id"], r["place_id"], r["name"], r["category"], r["phone"], r["address"],
                        r["rating"], r["review_count"], r["maps_url"], ""])
    return len(rows)
