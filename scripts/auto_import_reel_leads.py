#!/usr/bin/env python3
"""
auto_import_reel_leads.py — daily post-scrape router (publish-only-if-KNOWN).

User rule: ONLY publish places we KNOW are halal. If unsure → call list, never the map.

So for each new reel-halal lead (a reel/caption/audio asserted halal):
  - web_verified == "yes"  → INDEPENDENTLY CONFIRMED halal online → PUBLISH (partial_halal,
    community-sourced). This is "known halal".
  - otherwise (web 'unknown' — the hidden-halal norm, or no verify) → DO NOT publish.
    Append to call_sheet_reel.csv so the user can CALL to confirm before it goes live.
Dedup vs DB, done-file tracked, guarded (no groceries / national chains / known-not-halal /
banquet halls). Run AFTER the scrape (daily_discover.sh / launchd does this).

BUDGET: this script makes NO metered calls — it only reads/writes Supabase (unmetered)
and the local CSVs. The paid work (Apify, Places, Claude) already happened upstream in
discover_social.py and is billed to the shared ledger there, so nothing here hooks
budget.py and there is no cap to stop at.
"""
from __future__ import annotations
import csv, re, os, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
HW={"apikey":KEY,"Authorization":f"Bearer {KEY}","Content-Type":"application/json","Prefer":"return=minimal"}
HR={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
CSV_FILE="social_discoveries.csv"; DONE="reel_import_done.txt"; KNOWN="known_not_halal.csv"
CALLS="call_sheet_reel.csv"
GENERIC={"giant","diego","pochos","sizzle","etta","boka","addah","arzu","nashmi","cardamom"}
CHAINS={"buffalowildwings","wingstop","giordanos","bbqchicken","nandosperiperi","chipotle","subway",
    "mcdonalds","kfc","popeyes","raisingcanes","chickfila","fiveguys","shakeshack","portillos",
    "dunkin","starbucks","dominos","papajohns","littlecaesars","pizzahut","jimmyjohns"}

def nn(s): return re.sub(r'[^a-z0-9]','',(s or '').lower())
def na(s):
    s=(s or '').lower(); s=re.sub(r',?\s*usa$','',s); return re.sub(r'[^a-z0-9]','',s)[:14]
def is_grocery(name):
    n=name.lower(); return any(w in n for w in ('grocer','supermarket','produce','market','mart',
        'meat &','meat and','banquet','catering','hall','wholesale'))
def is_generic(name):
    return nn(name) in GENERIC or nn(name) in CHAINS or len(name.split())<=1
def load_known_not_halal():
    out=set()
    if os.path.exists(KNOWN):
        for r in csv.DictReader(open(KNOWN)):
            if r.get("name"): out.add(nn(r["name"]))
    return out
KNOWN_NOT=load_known_not_halal()
def is_known_not(n):
    """Same rule as discover_social.is_known_not_halal: exact match always; substring
    only for distinctive keys (>=8 chars); short keys ("aba") only as a prefix."""
    for k in KNOWN_NOT:
        if not k: continue
        if k==n or (len(k)>=8 and k in n) or (len(n)>=8 and n in k) or (len(k)<8 and n.startswith(k)):
            return True
    return False

def to_calls(rows):
    newf=not os.path.exists(CALLS)
    with open(CALLS,"a",newline="") as f:
        w=csv.writer(f)
        if newf: w.writerow(["priority","name","address","reason"])
        for r in rows:
            w.writerow(["HIGH (reel said halal, unconfirmed)", r['name'], r.get('address',''),
                        f"Featured as halal in a {r.get('platform','social')} reel; web couldn't confirm → CALL before publishing"])

def main():
    if not os.path.exists(CSV_FILE): print("no social_discoveries.csv"); return
    db=requests.get(f"{URL}/rest/v1/restaurants",headers=HR,params={"select":"name,address","limit":"2000"},timeout=30).json()
    db_names={nn(r['name']) for r in db}; db_keys={(nn(r['name']),na(r['address'])) for r in db}
    done=set(l.strip() for l in open(DONE)) if os.path.exists(DONE) else set()

    seen=set(); imp=0; to_call=[]
    for r in csv.DictReader(open(CSV_FILE)):
        nm=r.get('name','') or ''; addr=r.get('address','') or ''
        if r.get('halal_signal') not in ('fully_halal','partial_halal'): continue
        if not nm or not (', IL' in addr or addr.endswith('IL')) or not r.get('latitude'): continue
        key=nn(nm)+"|"+na(addr)
        if key in done or key in seen: continue
        seen.add(key)
        if (nn(nm),na(addr)) in db_keys or nn(nm) in db_names:
            done.add(key); open(DONE,"a").write(key+"\n"); continue
        if is_grocery(nm) or is_generic(nm) or is_known_not(nn(nm)):
            open(DONE,"a").write(key+"\n"); continue
        # THE RULE: publish only if INDEPENDENTLY web-confirmed halal. Else → call list.
        if r.get('web_verified') == 'yes':
            payload={"name":nm,"address":addr,"halal_status":r.get('halal_status') if r.get('halal_status') in ('fully_halal','partial_halal') else 'partial_halal',
                "latitude":float(r['latitude']),"longitude":float(r['longitude']),
                "verified_by":"community","certification_type":"ai_verified","confidence_score":0.8,
                "alcohol_served":False,"google_place_id":r.get('place_id') or None,
                "notes":f"Reel-discovered, web-verified halal {r.get('verify_sources','')[:120]}"}
            if requests.post(f"{URL}/rest/v1/restaurants",headers=HW,json=payload,timeout=20).status_code in (200,201,204):
                imp+=1; print(f"  PUBLISHED (web-confirmed): {nm}", flush=True)
        else:
            to_call.append(r)
        open(DONE,"a").write(key+"\n")
    if to_call: to_calls(to_call)
    print(f"auto_import_reel_leads: PUBLISHED {imp} (web-confirmed) | sent {len(to_call)} unsure → {CALLS}", flush=True)

if __name__=="__main__":
    main()
