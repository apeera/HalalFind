#!/usr/bin/env python3
"""
unattended_worker3.py — away-session worker, round 3.
Menu supply-chain engine on a curated list of upscale-Italian steakhouses + premium-beef
spots (the PROVEN-yield categories: RPM Italian, Monteverde, Dēliz all hit on Australian/
premium wagyu). Avoids Japanese/Korean BBQ (domestic, low yield). Imports partial_halal
ONLY when a specific halal dish is named (guard). Resumable, dedup vs DB.
"""
from __future__ import annotations
import os, re, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import discover_social as d
import infer_menu_supply as m

URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
HW={"apikey":KEY,"Authorization":f"Bearer {KEY}","Content-Type":"application/json","Prefer":"return=minimal"}
HR={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
DONE="menu_worker3_done.txt"; RESULTS="menu_worker3_results.json"; KNOWN="known_not_halal.csv"

TARGETS=[
 # upscale Italian steakhouses (proven category)
 "Gibsons Italia Chicago","Siena Tavern Chicago","Formento's Chicago","Nonnina Chicago",
 "Volare Ristorante Italiano Chicago","Coco Pazzo Chicago","Bar Siena Chicago","Tavernita Chicago",
 "The Florentine Chicago","Acanto Chicago","Pelago Ristorante Chicago","Nicks on Halsted",
 # steakhouses / premium beef not yet researched
 "The Dearborn Chicago","Pearl Tavern Chicago","Carmine's Chicago","Rosebud on Rush Chicago",
 # Argentine / Latin premium beef
 "Folklore Argentine Grill Chicago","Rural Society Chicago","La Scarola Chicago",
 # churrascaria / other
 "Brazil Brazil Restaurant Chicago","Fogo de Chao Rosemont",
]

def nn(s): return re.sub(r'[^a-z0-9]','',(s or '').lower())
def na(s):
    s=(s or '').lower(); s=re.sub(r',?\s*usa$','',s); return re.sub(r'[^a-z0-9]','',s)[:14]
def db_index():
    db=requests.get(f"{URL}/rest/v1/restaurants",headers=HR,params={"select":"name,address","limit":"2000"},timeout=30).json()
    return {nn(r['name']) for r in db}, {(nn(r['name']),na(r['address'])) for r in db}
def load_done(): return set(l.strip() for l in open(DONE)) if os.path.exists(DONE) else set()
def mark(k):
    with open(DONE,"a") as f: f.write(k+"\n")

def main():
    db_names, db_keys = db_index()
    done=load_done()
    out=[]; imp=0; nothalal=0
    if os.path.exists(RESULTS):
        try: out=json.load(open(RESULTS))
        except Exception: out=[]
    for q in TARGETS:
        qk=nn(q)
        if qk in done or len(q.strip())<4: continue
        p=d.resolve_place(q); mark(qk)
        if not p or not p.get("address"): print(f"  {q}: no resolve", flush=True); continue
        if (nn(p['resolved_name']),na(p['address'])) in db_keys or nn(p['resolved_name']) in db_names:
            print(f"  {p['resolved_name']}: already in DB", flush=True); continue
        res=m.research_claude(p["resolved_name"], p["address"], "")
        if not res: print(f"  {p['resolved_name']}: no result", flush=True); continue
        st=res.get("restaurant_halal_status","unverified")
        dishes=[x['dish'] for x in res.get('meat_dishes',[]) if x.get('dish_halal') in ('yes','likely')]
        print(f"  {p['resolved_name']} → {st} ({res.get('confidence')}) dishes={len(dishes)}", flush=True)
        rec={"name":p["resolved_name"],"address":p["address"],"status":st,"dishes":dishes,
             "confidence":res.get("confidence"),"summary":res.get("hidden_halal_summary","")}
        out.append(rec); json.dump(out, open(RESULTS,"w"), indent=1)
        if st=="partial_halal" and dishes:
            payload={"name":p["resolved_name"],"address":p["address"],"halal_status":"partial_halal",
                "latitude":p["latitude"],"longitude":p["longitude"],"verified_by":"community",
                "certification_type":"ai_verified","confidence_score":min(max(float(res.get('confidence') or 0.8),0),1),
                "alcohol_served":True,"halal_dishes":dishes,"google_place_id":p.get("place_id") or None,
                "notes":f"HIDDEN HALAL (menu supply-chain) 2026-06-20. {res.get('hidden_halal_summary','')[:200]}"}
            if requests.post(f"{URL}/rest/v1/restaurants",headers=HW,json=payload,timeout=20).status_code in (200,201,204):
                imp+=1; print(f"    ✓ imported | halal: {', '.join(dishes)[:50]}", flush=True)
    print(f"\nWORKER3 COMPLETE: imported {imp} | researched {len(out)}", flush=True)

if __name__=="__main__":
    try: main()
    except Exception as e: print("WORKER3 ERROR:", e, flush=True)
