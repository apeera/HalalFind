from __future__ import annotations
import csv, re, os, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)),".env"))
import discover_social as d
URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
HW={"apikey":KEY,"Authorization":f"Bearer {KEY}","Content-Type":"application/json","Prefer":"return=minimal"}
HR={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
DONE="catchup_verify_done.txt"; CALLS="call_sheet_reel.csv"; KNOWN="known_not_halal.csv"
def nn(s): return re.sub(r'[^a-z0-9]','',(s or '').lower())
def na(s):
    s=(s or '').lower(); s=re.sub(r',?\s*usa$','',s); return re.sub(r'[^a-z0-9]','',s)[:14]
def grocery(n): return any(w in n.lower() for w in('grocer','market','mart','banquet','catering','hall','produce'))
db=requests.get(f"{URL}/rest/v1/restaurants",headers=HR,params={"select":"name,address","limit":"2000"},timeout=30).json()
db_names={nn(r['name']) for r in db}; db_keys={(nn(r['name']),na(r['address'])) for r in db}
done=set(l.strip() for l in open(DONE)) if os.path.exists(DONE) else set()
rows=list(csv.DictReader(open("social_discoveries.csv")))
# reel-halal leads with a resolved IL place, NOT already verified/in-DB
cand=[]
seen=set()
for r in rows:
    nm=r.get('name','') or ''; addr=r.get('address','') or ''
    if r.get('halal_signal') not in ('fully_halal','partial_halal'): continue
    if r.get('flag') not in ('ready','needs_manual_review'): continue
    if not nm or not (', IL' in addr or addr.endswith('IL')) or not r.get('latitude'): continue
    if grocery(nm) or len(nm.split())<=1: continue
    k=nn(nm)+"|"+na(addr)
    if k in seen or k in done or (nn(nm),na(addr)) in db_keys or nn(nm) in db_names: continue
    seen.add(k); cand.append(r)
print(f"{len(cand)} catch-up reel-halal leads to verify", flush=True)
pub=call=0
for r in cand:
    nm=r['name']; addr=r['address']
    v=d.verify_halal_online(nm, addr)
    open(DONE,"a").write(nn(nm)+"|"+na(addr)+"\n")
    if v and v.get('confirmed')=='yes' and v.get('halal_status') in ('fully_halal','partial_halal'):
        payload={"name":nm,"address":addr,"halal_status":v['halal_status'],
            "latitude":float(r['latitude']),"longitude":float(r['longitude']),
            "verified_by":"community","certification_type":"ai_verified","confidence_score":min(max(float(v.get('confidence') or 0.8),0),1),
            "alcohol_served":bool(v.get('alcohol_served') is True),"google_place_id":r.get('place_id') or None,
            "notes":f"Reel-discovered + web-VERIFIED halal 2026-06-20. {v.get('reasoning','')[:160]}"}
        if requests.post(f"{URL}/rest/v1/restaurants",headers=HW,json=payload,timeout=20).status_code in (200,201,204):
            pub+=1; print(f"  PUBLISHED (known): {v['halal_status']} {nm}", flush=True)
    elif v and v.get('confirmed')=='no':
        open(KNOWN,"a").write(f'"{nm}","{addr}",web-verified not halal 2026-06-20,web_verify,2026-06-20\n')
    else:
        newf=not os.path.exists(CALLS)
        with open(CALLS,"a",newline="") as f:
            w=csv.writer(f)
            if newf: w.writerow(["priority","name","address","reason"])
            w.writerow(["HIGH (reel said halal, unconfirmed)",nm,addr,"Reel said halal; web unconfirmed → CALL"]); call+=1
print(f"\ncatch_up_verify: PUBLISHED {pub} known | {call} → call list", flush=True)
