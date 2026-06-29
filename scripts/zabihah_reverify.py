from __future__ import annotations
import os, re, csv, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)),".env"))
import discover_social as d
URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
HW={"apikey":KEY,"Authorization":f"Bearer {KEY}","Content-Type":"application/json","Prefer":"return=minimal"}
HR={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
DONE="zabihah_reverify_done.txt"; CALLS="call_sheet_zabihah.csv"; KNOWN="known_not_halal.csv"
def nn(s): return re.sub(r'[^a-z0-9]','',(s or '').lower())
def fetch():
    rows,off=[],0
    while True:
        r=requests.get(f"{URL}/rest/v1/restaurants",headers=HR,params={"notes":"ilike.*Zabihah.com-listed*","select":"id,name,address,latitude,longitude","limit":1000,"offset":off},timeout=40).json()
        rows+=r
        if len(r)<1000: break
        off+=1000
    return rows
def main():
    done=set(l.strip() for l in open(DONE)) if os.path.exists(DONE) else set()
    rows=[r for r in fetch() if str(r["id"]) not in done]
    print(f"{len(rows)} Zabihah cuisine-prior imports to re-verify (publish only confirmed)", flush=True)
    keep=demoted=removed=0
    for r in rows:
        v=d.verify_halal_online(r["name"], r["address"])
        open(DONE,"a").write(str(r["id"])+"\n")
        if v and v.get("confirmed")=="yes" and v.get("halal_status") in ("fully_halal","partial_halal"):
            # KNOWN — keep, upgrade the record to reflect real verification
            patch={"halal_status":v["halal_status"],"certification_type":"ai_verified",
                   "confidence_score":min(max(float(v.get("confidence") or 0.85),0),1),
                   "notes":f"Zabihah-listed + web-VERIFIED halal 2026-06-20. {v.get('reasoning','')[:170]}"}
            requests.patch(f"{URL}/rest/v1/restaurants",headers=HW,params={"id":f"eq.{r['id']}"},json=patch,timeout=20)
            keep+=1
        elif v and v.get("confirmed")=="no":
            with open(KNOWN,"a") as f: f.write(f'"{r["name"]}","{r["address"]}",Zabihah-listed but web-verified NOT halal 2026-06-20,web_verify,2026-06-20\n')
            requests.delete(f"{URL}/rest/v1/restaurants",headers=HW,params={"id":f"eq.{r['id']}"},timeout=20)
            removed+=1; print(f"  REMOVED (not halal): {r['name']}", flush=True)
        else:
            # unknown — UNSURE → unpublish, send to call queue (the rule)
            newf=not os.path.exists(CALLS)
            with open(CALLS,"a",newline="") as f:
                w=csv.writer(f)
                if newf: w.writerow(["priority","name","address","reason"])
                w.writerow(["MED (Zabihah-listed, web unconfirmed)",r["name"],r["address"],"On Zabihah directory + halal-leaning cuisine but web couldn't confirm → CALL to confirm before re-publishing"])
            requests.delete(f"{URL}/rest/v1/restaurants",headers=HW,params={"id":f"eq.{r['id']}"},timeout=20)
            demoted+=1
        if (keep+demoted+removed)%25==0: print(f"  ...{keep} kept, {demoted} →call, {removed} removed", flush=True)
    print(f"\nZABIHAH RE-VERIFY DONE: KEPT(confirmed) {keep} | →call-queue {demoted} | removed(not halal) {removed}", flush=True)
if __name__=="__main__":
    try: main()
    except Exception as e: print("ERROR:", e, flush=True)
