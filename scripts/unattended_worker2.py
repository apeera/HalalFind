#!/usr/bin/env python3
"""
unattended_worker2.py — away-session worker, round 2.
Phase B: recover Zabihah halal-cuisine leads that FAILED the restaurant text-search
         geocode, by geocoding their ADDRESS directly (Google Geocoding API). Import
         the recovered ones as fully_halal (halal cuisine + Zabihah directory prior).
Phase C: menu supply-chain engine on a fresh batch of WAGYU-LIKELY spots (premium
         Japanese/Korean wagyu, upscale Italian) — places that source imported (often
         halal) wagyu, vs the domestic-Angus mainstream chophouses (low yield).
Resumable (skip-files), dedup vs DB, import guards. Safe unattended.
"""
from __future__ import annotations
import os, re, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import discover_social as d
import infer_menu_supply as m

URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]; GKEY=os.environ["GOOGLE_PLACES_API_KEY"]
HW={"apikey":KEY,"Authorization":f"Bearer {KEY}","Content-Type":"application/json","Prefer":"return=minimal"}
HR={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
DONE_B="zabihah_recover_done.txt"; DONE_C="menu_wagyu_done.txt"

def nn(s): return re.sub(r'[^a-z0-9]','',(s or '').lower())
def na(s):
    s=(s or '').lower(); s=re.sub(r',?\s*usa$','',s); return re.sub(r'[^a-z0-9]','',s)[:14]
def db_index():
    db=requests.get(f"{URL}/rest/v1/restaurants",headers=HR,params={"select":"name,address","limit":"2000"},timeout=30).json()
    return {nn(r['name']) for r in db}, {(nn(r['name']),na(r['address'])) for r in db}
def load_done(p): return set(l.strip() for l in open(p)) if os.path.exists(p) else set()
def mark(p,k):
    with open(p,"a") as f: f.write(k+"\n")
def is_grocery(r):
    nm=(r.get('name') or '').lower(); cz=(r.get('cuisine') or '').lower()
    return 'grocer' in cz or any(w in nm for w in ('grocery','supermarket'))
def insert(name,address,status,lat,lng,pid,dishes,note,conf):
    payload={"name":name,"address":address,"halal_status":status,"latitude":lat,"longitude":lng,
        "verified_by":"community","certification_type":"community_verified","confidence_score":min(max(conf,0),1),
        "google_place_id":pid or None,"halal_dishes":dishes or [],
        "alcohol_served":False if status=="fully_halal" else True,"notes":note[:240]}
    return requests.post(f"{URL}/rest/v1/restaurants",headers=HW,json=payload,timeout=20).status_code in (200,201,204)

def geocode(address):
    try:
        r=requests.get("https://maps.googleapis.com/maps/api/geocode/json",
                       params={"address":address,"key":GKEY,"region":"us"},timeout=15)
        res=r.json().get("results",[])
        if not res: return None
        loc=res[0]["geometry"]["location"]
        # must be in Illinois
        if not any("IL" in c.get("short_name","") or "Illinois" in c.get("long_name","")
                   for c in res[0].get("address_components",[])): return None
        return loc["lat"], loc["lng"], res[0].get("place_id")
    except Exception:
        return None

def phaseB():
    print("=== PHASE B: recover geocode-failed Zabihah halal-cuisine leads ===", flush=True)
    db_names, db_keys = db_index()
    done=load_done(DONE_B)
    lean=json.load(open("zabihah_lean.json"))
    rec=skp=fail=0
    for r in lean:
        nm=r.get('name','') or ''; addr=r.get('address','') or ''
        key=nn(nm)
        if not nm or key in done: continue
        if is_grocery(r) or (nn(nm),na(addr)) in db_keys or key in db_names:
            mark(DONE_B,key); skp+=1; continue
        g=geocode(f"{nm}, {addr}") or geocode(addr)
        mark(DONE_B,key)
        if not g: fail+=1; continue
        lat,lng,pid=g
        if insert(nm, addr, "fully_halal", lat, lng, pid, [],
                  f"Zabihah.com-listed halal-cuisine ({r.get('cuisine','')[:35]}); geocode-recovered 2026-06-19.", 0.78):
            rec+=1
            if rec%20==0: print(f"  ...recovered {rec}", flush=True)
    print(f"PHASE B done: recovered {rec} | geocode-still-fail {fail} | skipped {skp}", flush=True)

WAGYU_TARGETS=["Roka Akor Chicago","Momotaro Chicago","Sushisamba Chicago","Kamehachi Chicago",
 "Manna BBQ Chicago","Daebak Korean BBQ Chicago","Seoul Gabi Chicago","En Hakkore Chicago",
 "RPM Italian Chicago","Alla Vita Chicago","Etta Chicago","Monteverde Chicago","Rural Society Chicago",
 "Maple & Ash"]

def phaseC():
    print("\n=== PHASE C: menu engine on wagyu-likely spots ===", flush=True)
    db_names, db_keys = db_index()
    done=load_done(DONE_C)
    imp=0
    for q in WAGYU_TARGETS:
        if nn(q) in done: continue
        p=d.resolve_place(q); mark(DONE_C, nn(q))
        if not p or not p.get("address"): print(f"  {q}: no resolve", flush=True); continue
        if (nn(p['resolved_name']),na(p['address'])) in db_keys or nn(p['resolved_name']) in db_names:
            print(f"  {p['resolved_name']}: in DB", flush=True); continue
        res=m.research_claude(p["resolved_name"], p["address"], "")
        if not res: print(f"  {p['resolved_name']}: no result", flush=True); continue
        st=res.get("restaurant_halal_status","unverified")
        dishes=[x['dish'] for x in res.get('meat_dishes',[]) if x.get('dish_halal') in ('yes','likely')]
        print(f"  {p['resolved_name']} → {st} ({res.get('confidence')}) dishes={len(dishes)}", flush=True)
        if st=="partial_halal" and dishes:
            if insert(p["resolved_name"], p["address"], "partial_halal", p["latitude"], p["longitude"],
                      p.get("place_id"), dishes, f"HIDDEN HALAL (menu supply-chain) 2026-06-19. {res.get('hidden_halal_summary','')[:200]}",
                      float(res.get("confidence") or 0.8)):
                imp+=1; print(f"    ✓ imported | halal: {', '.join(dishes)[:50]}", flush=True)
    print(f"PHASE C done: imported {imp}", flush=True)

if __name__=="__main__":
    try: phaseB()
    except Exception as e: print("PHASE B ERROR:", e, flush=True)
    try: phaseC()
    except Exception as e: print("PHASE C ERROR:", e, flush=True)
    print("\nWORKER2 COMPLETE.", flush=True)
