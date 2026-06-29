from __future__ import annotations
import os, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)),".env"))
import infer_menu_supply as m
import discover_social as d
URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
h={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
# Chicago steakhouses / upscale-American / wagyu — the hidden-halal sweet spot
# (premium beef programs are the ones most likely to carry AUS/NZ wagyu = often halal)
TARGETS=["Ocean Prime Chicago","Maple & Ash","Swift & Sons","Bavette's Bar & Boeuf",
 "Steak 48 Chicago","GT Prime Steakhouse","Prime & Provisions","Mastro's Steakhouse Chicago",
 "Chicago Cut Steakhouse","Boeufhaus","Gibsons Bar & Steakhouse","Au Cheval Chicago"]
def in_db(name,addr):
    r=requests.get(f"{URL}/rest/v1/restaurants",headers=h,params={"name":f"eq.{name}","select":"id,halal_status"},timeout=20).json()
    return r[0] if r else None
out=[]
for nm in TARGETS:
    p=d.resolve_place(nm)
    if not p or not p.get("address"): print(f"  {nm}: couldn't resolve"); continue
    print(f"{p['resolved_name']} ({p['address'][:34]}) ...", flush=True)
    res=m.research_claude(p["resolved_name"], p["address"], "")
    if not res: print("   → no result"); continue
    st=res.get("restaurant_halal_status","unverified"); cf=res.get("confidence",0)
    print(f"   → {st} (conf {cf}) | {res.get('hidden_halal_summary','')[:150]}")
    out.append({"query":nm,"name":p["resolved_name"],"address":p["address"],
                "latitude":p["latitude"],"longitude":p["longitude"],"place_id":p["place_id"],**res})
json.dump(out, open("steakhouse_results.json","w"), indent=1)
print(f"\nwrote {len(out)} results")
