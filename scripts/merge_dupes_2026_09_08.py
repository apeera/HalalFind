#!/usr/bin/env python3
"""One-shot: merge the 5 confirmed duplicate listings found by the 2026-09-08 refresh.

    python3 merge_dupes_2026_09_08.py            # dry-run: print the plan, change nothing
    python3 merge_dupes_2026_09_08.py --apply    # execute

Each pair is (keep = the row Google recognizes, dup = spelling/accent variant at the
SAME address). The merge copies the higher-trust verdict (manual > community) and any
missing contact fields onto the kept row, repoints user_favorites, then deletes the
duplicate. Full pre-merge row snapshots: session scratchpad dupe_pairs_backup_2026-09-08.json.
Never touches any other row; every lookup must match exactly one row or the pair is skipped.
"""
import json, sys, urllib.parse, urllib.request, os

HERE = os.path.dirname(os.path.abspath(__file__))
env = {}
for line in open(os.path.join(HERE, ".env")):
    line = line.strip()
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1); env[k] = v.strip().strip('"').strip("'")
URL, SVC = env["SUPABASE_URL"], env["SUPABASE_SERVICE_KEY"]
H = {"apikey": SVC, "Authorization": f"Bearer {SVC}", "Content-Type": "application/json"}
APPLY = "--apply" in sys.argv

# (label, keep-row selector, dup-row selector) — selectors are PostgREST filter strings.
PAIRS = [
    ("Cafe 53 accent variant",
     "google_place_id=eq.ChIJdRVDO2wpDogRC1rjVaM3XUc",
     "name=eq.Cafe%2053&google_place_id=is.null"),
    ("Sifr same address",
     "google_place_id=eq.ChIJF5Jxe-4tDogRjL3u78pqCGA",
     "name=eq.Sifr&google_place_id=is.null"),
    ("Turquoise same address",
     "google_place_id=eq.ChIJx2NogmbSD4gRh-S-kW1wUNw",
     "name=eq.Turquoise%20Cafe%20%26%20Restaurant&google_place_id=is.null"),
    ("SoJu name variant",
     "google_place_id=eq.ChIJiwECKsYtDogRv5NcbQIhYnc",
     "name=eq.SoJu%20Korean%20BBQ&google_place_id=is.null"),
    ("Noon O Kabab spelling variant (4661 only)",
     "google_place_id=eq.ChIJr7g8WeXND4gRmKj_z_-JQuQ",
     "name=eq.Noon%20O%20Kabob&google_place_id=is.null&address=ilike.*4661*"),
]
PAIRS.append(("Chocolat Uzma Pilsen address variant",
    "name=eq.Chocolat%20Uzma&address=ilike.*18th*",
    "name=eq.Chocolat%20Uzma&address=ilike.*Halsted*"))
TRUST = {"manual": 3, "owner": 3, "ai_call": 2, "community": 2, None: 0, "": 0}
SEL = "id,name,address,halal_status,verified_by,confidence_score,notes,halal_dishes,phone,website,cuisine_type"


def req(path, method="GET", body=None):
    r = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body else None,
                               method=method, headers=H)
    resp = urllib.request.urlopen(r); raw = resp.read()
    return resp.status, (json.loads(raw) if raw else None)


def one(filt):
    _, rows = req(f"/rest/v1/restaurants?{filt}&select={SEL}")
    return rows[0] if len(rows) == 1 else None


for label, keep_f, dup_f in PAIRS:
    K, D = one(keep_f), one(dup_f)
    if not K or not D:
        print(f"⏭  {label}: {'keep' if not K else 'dup'} row not found (already merged?) — skipped")
        continue
    patch = {}
    if D["halal_status"] in ("fully_halal", "partial_halal") and (
            TRUST.get(D["verified_by"], 0) > TRUST.get(K["verified_by"], 0) or K["halal_status"] == "unverified"):
        patch.update({"halal_status": D["halal_status"], "verified_by": D["verified_by"],
                      "confidence_score": D["confidence_score"]})
        if D.get("halal_dishes"):
            patch["halal_dishes"] = D["halal_dishes"]
    for f in ("phone", "website", "cuisine_type"):
        if not K.get(f) and D.get(f):
            patch[f] = D[f]
    note = f"Merged duplicate row {D['id'][:8]} ('{D['name']}', {D['address'][:40]}) on 2026-09-08 — {label}."
    if D.get("notes"):
        note += f" | Dup notes: {D['notes'][:400]}"
    patch["notes"] = ((K.get("notes") or "") + " | " + note).strip(" |")[:2000]
    print(f"{'▶ APPLY' if APPLY else '· plan '} {label}\n"
          f"    keep {K['id'][:8]} {K['name']!r} ← verdict {patch.get('halal_status', K['halal_status'])}"
          f"/{patch.get('verified_by', K['verified_by'])}; delete {D['id'][:8]} {D['name']!r}")
    if not APPLY:
        continue
    _, favs = req(f"/rest/v1/user_favorites?restaurant_id=eq.{D['id']}&select=id")
    for f in favs or []:
        req(f"/rest/v1/user_favorites?id=eq.{f['id']}", "PATCH", {"restaurant_id": K["id"]})
    req(f"/rest/v1/restaurants?id=eq.{K['id']}", "PATCH", patch)
    st, _ = req(f"/rest/v1/restaurants?id=eq.{D['id']}", "DELETE")
    print(f"    ✅ favorites moved={len(favs or [])}, delete HTTP {st}")



# ── Added 2026-09-08 (web-research pass; sources in dupes_review CSV / session report) ──
# PHANTOM rows: the restaurant demonstrably does not operate at this address today
# (checked official locators + Yelp + press). Delete = remove misleading pin.
PHANTOMS = [
    ("The Halal Guys 3559 N Clark",   "name=eq.The%20Halal%20Guys&address=ilike.*3559*"),
    ("Tandoor Char House 835 N Michigan", "name=eq.Tandoor%20Char%20House&address=ilike.*Michigan*"),
    ("Naf Naf Grill 11 E Adams",      "name=eq.Naf%20Naf%20Grill&address=ilike.*Adams*"),
    ("Seedo's 11 N Clark",            "name=ilike.Seedo*&address=ilike.*11%20N%20Clark*"),
    ("Salam Restaurant 2617 W Devon", "name=eq.Salam%20Restaurant&address=ilike.*Devon*"),
    ("M'dakhan 2901 N Milwaukee",     "name=ilike.M*dakhan*&address=ilike.*Milwaukee*"),
    ("Cairo Kebab 3154 N Clark",      "name=eq.Cairo%20Kebab&address=ilike.*3154*"),
    ("Firefly Burger 2440 N Clark",   "name=eq.Firefly%20Burger&address=ilike.*Clark*"),
    ("Mazala Pizza 445 N Dearborn (moved to 70 W Huron)", "name=eq.Mazala%20Pizza&address=ilike.*Dearborn*"),
    ("Kababji Grill 4749 N Kedzie (is actually Kabobi across the street)", "name=eq.Kababji%20Grill&address=ilike.*4749*"),
    # extra dupes uncovered by research:
    ("LYRA Fulton-Market dup (kept row's address now corrected)", "id=eq.8779485d-1d0b-4a61-9985-09d703ae7113"),
    ("Noon O Kabob 4701 dup (kept row's address now corrected to 4701)", "id=eq.f90ead74-60f2-4064-a25d-5106bda9fcf7"),
]
# Chocolat Uzma Pilsen: keep 917 W 18th row, delete the 1900 S Halsted variant of the same shop

def run_phantoms():
    for label, filt in PHANTOMS:
        row = one(filt)
        if not row:
            print(f"⏭  {label}: not found (already removed?)"); continue
        print(f"{'▶ APPLY' if APPLY else '· plan '} DELETE phantom: {label}  [{row['id'][:8]} {row['halal_status']}]")
        if APPLY:
            _, favs = req(f"/rest/v1/user_favorites?restaurant_id=eq.{row['id']}&select=id")
            if favs:
                print(f"    !! {len(favs)} favorite(s) point here — leaving row, marking closed instead")
                req(f"/rest/v1/restaurants?id=eq.{row['id']}", "PATCH", {"is_closed": True})
                continue
            st, _ = req(f"/rest/v1/restaurants?id=eq.{row['id']}", "DELETE")
            print(f"    ✅ delete HTTP {st}")

run_phantoms()
print("\nDry run — re-run with --apply to execute." if not APPLY else "\nAll cleanup applied.")
