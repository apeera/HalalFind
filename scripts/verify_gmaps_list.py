#!/usr/bin/env python3
"""
verify_gmaps_list.py — verify a Google-Maps-list of halal places against the rule.
Re-fetches the last compass/crawler-google-places dataset (the 57 places, no re-scrape),
then for each: already in DB? known-not-halal? else web-verify → confirmed=publish,
no=known_not_halal, unknown=call list. Reports a clean breakdown.
"""
from __future__ import annotations
import os, re, csv, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)),".env"))
import discover_social as d
URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]; TOK=os.environ["APIFY_TOKEN"]
HW={"apikey":KEY,"Authorization":f"Bearer {KEY}","Content-Type":"application/json","Prefer":"return=minimal"}
HR={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
KNOWN="known_not_halal.csv"; CALLS="call_sheet_gmaps.csv"; OUT="gmaps_list_verified.csv"
def nn(s): return re.sub(r'[^a-z0-9]','',(s or '').lower())
def na(s):
    s=(s or '').lower(); s=re.sub(r',?\s*usa$','',s); return re.sub(r'[^a-z0-9]','',s)[:14]

def fetch_list():
    runs=requests.get(f"https://api.apify.com/v2/acts/compass~crawler-google-places/runs",
                      params={"token":TOK,"limit":3,"desc":"true"},timeout=30).json()["data"]["items"]
    ds=runs[0]["defaultDatasetId"]
    items=requests.get(f"https://api.apify.com/v2/datasets/{ds}/items",params={"token":TOK,"clean":"true"},timeout=60).json()
    return [it for it in items if isinstance(it,dict) and it.get("title")]

def main():
    places=fetch_list()
    print(f"{len(places)} places in the Maps list\n", flush=True)
    db=requests.get(f"{URL}/rest/v1/restaurants",headers=HR,params={"select":"name,address,halal_status","limit":"2000"},timeout=30).json()
    db_by={nn(r['name']):r for r in db}
    known={nn(r['name']) for r in csv.DictReader(open(KNOWN))} if os.path.exists(KNOWN) else set()
    out=[]; in_db=nothalal=pub=call=0
    for p in places:
        nm=p["title"]; addr=p.get("address","") or ""
        k=nn(nm)
        if k in db_by:
            st=db_by[k]['halal_status']; out.append((nm,"ALREADY IN DB",st)); in_db+=1; continue
        if any(x and (x in k or k in x) for x in known):
            out.append((nm,"KNOWN NOT HALAL","-")); nothalal+=1; continue
        v=d.verify_halal_online(nm, addr)
        if v and v.get("confirmed")=="yes" and v.get("halal_status") in ("fully_halal","partial_halal"):
            p2=d.resolve_place(f"{nm} {addr}")
            lat=(p2 or {}).get("latitude"); lng=(p2 or {}).get("longitude")
            if lat is not None:
                payload={"name":nm,"address":addr or (p2 or {}).get("address",""),"halal_status":v["halal_status"],
                    "latitude":lat,"longitude":lng,"verified_by":"community","certification_type":"ai_verified",
                    "confidence_score":min(max(float(v.get('confidence') or 0.8),0),1),
                    "alcohol_served":bool(v.get('alcohol_served') is True),
                    "notes":f"From a community Google-Maps list; web-VERIFIED halal 2026-06-20. {v.get('reasoning','')[:150]}"}
                if requests.post(f"{URL}/rest/v1/restaurants",headers=HW,json=payload,timeout=20).status_code in (200,201,204):
                    out.append((nm,"PUBLISHED (verified)",v['halal_status'])); pub+=1; continue
            out.append((nm,"verified but no geocode",v['halal_status'])); continue
        elif v and v.get("confirmed")=="no":
            with open(KNOWN,"a") as f: f.write(f'"{nm}","{addr}",gmaps-list but web not halal 2026-06-20,web_verify,2026-06-20\n')
            out.append((nm,"NOT HALAL (web)","-")); nothalal+=1
        else:
            newf=not os.path.exists(CALLS)
            with open(CALLS,"a",newline="") as f:
                w=csv.writer(f)
                if newf: w.writerow(["priority","name","address","reason"])
                w.writerow(["MED (gmaps list, unconfirmed)",nm,addr,"On a community halal list but web couldn't confirm → CALL"])
            out.append((nm,"UNSURE → call list","-")); call+=1
    with open(OUT,"w",newline="") as f:
        w=csv.writer(f); w.writerow(["name","verdict","status"]); w.writerows(out)
    print(f"\n=== VERDICT ({len(places)} places) ===", flush=True)
    print(f"  already in DB (verified): {in_db}", flush=True)
    print(f"  PUBLISHED (newly verified): {pub}", flush=True)
    print(f"  not halal: {nothalal}", flush=True)
    print(f"  unsure → call list: {call}", flush=True)
    print(f"\nfull table → {OUT}", flush=True)

if __name__=="__main__":
    try: main()
    except Exception as e: print("ERROR:", e, flush=True)
