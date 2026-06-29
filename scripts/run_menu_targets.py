from __future__ import annotations
import os, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)),".env"))
import infer_menu_supply as m
URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
h={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
TARGETS=["Wagyu House Chicago","Sizzle","Nando's PERi-PERi","Vasco's Peri Peri SCHAUMBURG",
         "Berwyn Harold's Chicken & Bar","Dell' Rooster Restaurant & Bar"]
out=[]
for nm in TARGETS:
    r=requests.get(f"{URL}/rest/v1/restaurants",headers=h,params={"name":f"eq.{nm}","select":"name,address"},timeout=20).json()
    if not r: print(f"  {nm}: not found"); continue
    addr=r[0]["address"]
    print(f"researching {nm} ...", flush=True)
    res=m.research_claude(nm, addr, "")
    if not res: print(f"  → no result"); continue
    st=res.get("restaurant_halal_status","unverified"); cf=res.get("confidence",0)
    print(f"  → {st} (conf {cf}) | {res.get('hidden_halal_summary','')[:140]}")
    out.append({"name":nm,"address":addr,**res})
json.dump(out, open("menu_targets_results.json","w"), indent=1)
print(f"\nwrote {len(out)} results to menu_targets_results.json")
if m.USAGE:
    t,ws,_=m.cost_summary(); print(f"cost: ${t:.3f} ({ws} web searches)")
