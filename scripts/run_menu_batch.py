from __future__ import annotations
import os, sys, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)),".env"))
import infer_menu_supply as m
import discover_social as d
URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
h={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
# High-yield sourcing-traceable categories: Brazilian (AUS/Brazil beef), Korean BBQ
# (wagyu), Argentine/Latin steak, more upscale steakhouses.
TARGETS=[
 "Fogo de Chão Chicago","Texas de Brazil Chicago","Chama Gaucha Brazilian Steakhouse",
 "Brazilian Bowl Chicago","Gogi Korean BBQ Chicago","San Soo Gab San Chicago",
 "Cho Sun Ok Chicago","Tango Sur Chicago","RPM Steak Chicago","Prime & Provisions Chicago",
 "GT Prime Steakhouse","Sepia Chicago","Boka Chicago","El Che Steakhouse Chicago"]
out=[]
for nm in TARGETS:
    p=d.resolve_place(nm)
    if not p or not p.get("address"): print(f"  {nm}: couldn't resolve"); continue
    print(f"{p['resolved_name']} ({p['address'][:32]}) ...", flush=True)
    res=m.research_claude(p["resolved_name"], p["address"], "")
    if not res: print("   → no result"); continue
    st=res.get("restaurant_halal_status","unverified"); cf=res.get("confidence",0)
    print(f"   → {st} (conf {cf}) | {res.get('hidden_halal_summary','')[:140]}")
    out.append({"query":nm,"name":p["resolved_name"],"address":p["address"],
                "latitude":p["latitude"],"longitude":p["longitude"],"place_id":p["place_id"],**res})
json.dump(out, open("menu_batch_results.json","w"), indent=1)
print(f"\nwrote {len(out)} results")
