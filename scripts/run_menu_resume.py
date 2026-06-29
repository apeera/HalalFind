from __future__ import annotations
import os, json, requests
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)),".env"))
import infer_menu_supply as m
import discover_social as d
URL=os.environ["SUPABASE_URL"]; KEY=os.environ["SUPABASE_SERVICE_KEY"]
h={"apikey":KEY,"Authorization":f"Bearer {KEY}"}
TARGETS=["Gyu-Kaku Japanese BBQ Chicago","The Capital Grille Chicago","Morton's The Steakhouse Chicago",
 "Rosebud Steakhouse Chicago","III Forks Chicago","Sullivan's Steakhouse Chicago","Kinzie Chophouse Chicago",
 "Chicago Chop House","David Burke's Primehouse Chicago","Tango Sur Chicago"]
out=[]
for q in TARGETS:
    p=d.resolve_place(q)
    if not p or not p.get("address"): print(f"  {q}: no resolve",flush=True); continue
    res=m.research_claude(p["resolved_name"], p["address"], "")
    if not res: print(f"  {p['resolved_name']}: no result",flush=True); continue
    st=res.get("restaurant_halal_status","unverified")
    dishes=[x['dish'] for x in res.get('meat_dishes',[]) if x.get('dish_halal') in ('yes','likely')]
    print(f"  {p['resolved_name']} → {st} ({res.get('confidence')}) | halal_dishes={len(dishes)}: {', '.join(dishes)[:50]}",flush=True)
    out.append({"query":q,"name":p["resolved_name"],"address":p["address"],"latitude":p["latitude"],
                "longitude":p["longitude"],"place_id":p["place_id"],"dishes":dishes,**res})
json.dump(out,open("menu_resume_results.json","w"),indent=1)
print(f"\nwrote {len(out)} results",flush=True)
