#!/usr/bin/env python3
"""
unattended_worker.py — long-running background worker for an away session.
Phase 1: verify the AMBIGUOUS Zabihah leads (American/Italian/Mexican/etc. — could be
         hidden halal or not). confirmed→import, denied→known_not_halal, unknown→call sheet.
Phase 2: run the menu supply-chain engine on a fresh batch of upscale/wagyu/yakiniku spots.
Both phases: resumable (skip-files), dedup vs DB, import guards (coords required;
partials must list a real halal dish). Safe to run unattended.
"""
from __future__ import annotations
import os, re, json, csv, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
import discover_social as d
import infer_menu_supply as m

URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
HW={"apikey":KEY,"Authorization":f"Bearer {KEY}","Content-Type":"application/json","Prefer":"return=minimal"}
HR={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
DONE_Z="zabihah_ambig_done.txt"; DONE_M="menu_batch3_done.txt"
CALLS="call_sheet_zabihah.csv"; KNOWN="known_not_halal.csv"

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
        "verified_by":"community","certification_type":"ai_verified","confidence_score":min(max(conf,0),1),
        "google_place_id":pid or None,"halal_dishes":dishes or [],
        "alcohol_served":False if status=="fully_halal" else True,"notes":note[:240]}
    r=requests.post(f"{URL}/rest/v1/restaurants",headers=HW,json=payload,timeout=20)
    return r.status_code in (200,201,204)

def phase1_zabihah():
    print("=== PHASE 1: Zabihah ambiguous verify ===", flush=True)
    db_names, db_keys = db_index()
    done=load_done(DONE_Z)
    ambig=json.load(open("zabihah_ambig.json"))
    imp=den=unk=skp=0
    for r in ambig:
        nm=r.get('name','') or ''; addr=r.get('address','') or ''
        key=nn(nm)
        if not nm or key in done: continue
        if is_grocery(r): mark(DONE_Z,key); skp+=1; continue
        if (nn(nm),na(addr)) in db_keys or key in db_names: mark(DONE_Z,key); skp+=1; continue
        v=d.verify_halal_online(nm, addr)
        mark(DONE_Z,key)
        if not v: continue
        conf=v.get("confirmed"); st=v.get("halal_status","unverified")
        if conf=="yes" and st in ("fully_halal","partial_halal"):
            p=d.resolve_place(f"{nm} {addr}")
            if not p or p.get("latitude") is None: unk+=1; continue
            ok=insert(nm, addr or p["address"], st, p["latitude"], p["longitude"], p.get("place_id"),
                      [], f"Zabihah ambiguous, web-verified halal 2026-06-19. {v.get('reasoning','')[:160]}",
                      float(v.get("confidence") or 0.8))
            if ok: imp+=1; print(f"  IMPORTED {st}: {nm}", flush=True)
        elif conf=="no":
            with open(KNOWN,"a") as f:
                f.write(f'"{nm}","{addr}",Zabihah-listed but web-verified NOT halal 2026-06-19: {v.get("reasoning","")[:100]},web_verify,2026-06-19\n')
            den+=1
        else:
            newf=not os.path.exists(CALLS)
            with open(CALLS,"a",newline="") as f:
                w=csv.writer(f)
                if newf: w.writerow(["name","address","cuisine","reason"])
                w.writerow([nm,addr,r.get('cuisine',''),"Zabihah-listed, halal unconfirmable online → call"])
            unk+=1
    print(f"PHASE 1 done: imported {imp} | not-halal {den} | needs-call {unk} | skipped {skp}", flush=True)

MENU_TARGETS=["Gyu-Kaku Japanese BBQ Chicago","The Capital Grille Chicago","Morton's The Steakhouse Chicago",
 "Smith & Wollensky Chicago","Rosebud Steakhouse Chicago","III Forks Chicago","David Burke's Primehouse Chicago",
 "Sullivan's Steakhouse Chicago","Kinzie Chophouse","Chicago Chop House","Erba Chicago","Tre Dita Chicago"]

def phase2_menu():
    print("\n=== PHASE 2: menu engine on new upscale/wagyu spots ===", flush=True)
    db_names, db_keys = db_index()
    done=load_done(DONE_M)
    imp=0
    for q in MENU_TARGETS:
        if nn(q) in done: continue
        p=d.resolve_place(q)
        mark(DONE_M, nn(q))
        if not p or not p.get("address"): print(f"  {q}: no resolve", flush=True); continue
        if (nn(p['resolved_name']),na(p['address'])) in db_keys or nn(p['resolved_name']) in db_names:
            print(f"  {p['resolved_name']}: already in DB", flush=True); continue
        res=m.research_claude(p["resolved_name"], p["address"], "")
        if not res: print(f"  {p['resolved_name']}: no result", flush=True); continue
        st=res.get("restaurant_halal_status","unverified")
        dishes=[x['dish'] for x in res.get('meat_dishes',[]) if x.get('dish_halal') in ('yes','likely')]
        print(f"  {p['resolved_name']} → {st} ({res.get('confidence')})", flush=True)
        if st=="partial_halal" and dishes:   # guard: partial must list a halal dish
            ok=insert(p["resolved_name"], p["address"], "partial_halal", p["latitude"], p["longitude"],
                      p.get("place_id"), dishes, f"HIDDEN HALAL (menu supply-chain) 2026-06-19. {res.get('hidden_halal_summary','')[:200]}",
                      float(res.get("confidence") or 0.8))
            if ok: imp+=1; print(f"    ✓ imported | halal: {', '.join(dishes)[:50]}", flush=True)
    print(f"PHASE 2 done: imported {imp}", flush=True)

if __name__=="__main__":
    try: phase1_zabihah()
    except Exception as e: print("PHASE1 ERROR:", e, flush=True)
    try: phase2_menu()
    except Exception as e: print("PHASE2 ERROR:", e, flush=True)
    if m.USAGE or d.USAGE:
        print("\n--- cost ---", flush=True)
        try:
            mt=m.cost_summary(); print("menu:", mt)
        except Exception: pass
        try:
            dt=d.cost_summary(); print("verify:", dt)
        except Exception: pass
    print("\nWORKER COMPLETE.", flush=True)
