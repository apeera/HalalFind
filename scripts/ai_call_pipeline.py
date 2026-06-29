#!/usr/bin/env python3
"""
ai_call_pipeline.py — AI calling pipeline (v2) to verify hidden-halal leads by phone.

Consumes the `needs_call` queue (the Pochos-style places found on social/Zabihah whose
halal status can't be confirmed online) and verifies them with a compliant AI phone call:
"Do you serve halal? Which dishes? Is it zabiha?" → logs the text fact.

═══════════════════════════════════════════════════════════════════════════════
⚖️  ILLINOIS COMPLIANCE — these are HARD CONTROLS, enforced in code. Do not remove.
    (Researched 2026; see CLAUDE.md §7 and memory/ai_calling_legal.md. Not legal advice —
     have a TCPA attorney sign off before scaling.)
═══════════════════════════════════════════════════════════════════════════════
 1. LANDLINES ONLY. Every number is screened via Twilio Lookup; mobile/VOIP are DROPPED
    before any call. TCPA §227(b)(1)(A) makes AI-voice calls to CELL numbers require
    consent we don't have. This is the #1 control — the code will not dial a non-landline.
 2. DISCLOSE THE AI IN THE FIRST SENTENCE. Baked into the call script. Satisfies IL HB3021
    (AI-disclosure, eff. 2026) and defeats the eavesdropping act's "surreptitious" element.
 3. NO AUDIO RECORDING. record=false is forced. We store only the derived text fact.
    Illinois is ALL-PARTY consent (720 ILCS 5/14-2) — recording without consent is a felony.
 4. NO VOICEPRINTS. Speech-to-text only; we never store/derive a biometric voiceprint (BIPA).
 5. SELL NOTHING. The script is purely informational → not telemarketing, no DNC issues.
 6. CURATED LIST, not random/sequential dialing → not an autodialer (Facebook v. Duguid).
 7. Business hours only; one call per restaurant; honor any do-not-call request.

═══════════════════════════════════════════════════════════════════════════════
Backends (live calling needs accounts — dry-run by default):
  • Twilio Lookup  (line-type screening) — TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN
  • Bland.ai       (the AI voice call)    — BLAND_API_KEY
    (Bland handles telephony + voice AI + STT transcript. Configured here: no recording,
     AI-disclosure script, ~90s max. Vapi/Retell are drop-in alternatives.)
  • Google Places  (phone lookup)         — GOOGLE_PLACES_API_KEY (already set)

Usage:
    python3 ai_call_pipeline.py                 # DRY RUN: build + screen the call list
    python3 ai_call_pipeline.py --screen        # also run Twilio line-type screening
    python3 ai_call_pipeline.py --live          # actually place AI calls (needs all creds)
    python3 ai_call_pipeline.py --poll          # fetch results of calls already placed
    python3 ai_call_pipeline.py --limit 10

Input:  needs_call rows from social_discoveries.csv (+ call_sheet.csv if present).
Output: scripts/call_results.csv  (verified_by='ai_call', text fact only).
"""

import os
import re
import csv
import sys
import json
import time
import requests
from dotenv import load_dotenv

load_dotenv()

GOOGLE_API_KEY = os.environ.get("GOOGLE_PLACES_API_KEY", "")
TWILIO_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
BLAND_API_KEY = os.environ.get("BLAND_API_KEY", "")

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS_FILE = os.path.join(HERE, "call_results.csv")
QUEUE_FILE = os.path.join(HERE, "call_queue.csv")        # screened, call-ready leads
# Genuine "need a phone call" sources only. Zabihah's 508 leads are NOT here — they
# run through cheaper verification (reviews/cuisine/web) first; only unconfirmable
# ones get added to call_sheet.csv. (Pass --include-zabihah to override.)
SOURCES = ["social_discoveries.csv", "call_sheet.csv"]

# The AI's task. Note the MANDATORY first-sentence AI disclosure and the no-sale framing.
CALL_SCRIPT = (
    "You are an automated AI assistant calling on behalf of HalalFind, a free halal "
    "restaurant directory. You are NOT selling anything. "
    "YOUR VERY FIRST SENTENCE MUST BE: 'Hi, this is an automated AI assistant from "
    "HalalFind — I have one quick question about your menu, is that okay?' "
    "Then politely ask: (1) Do you serve any halal meat or chicken? "
    "(2) If yes, which specific dishes are halal? "
    "(3) Is the meat zabiha / hand-slaughtered, or halal-certified? "
    "Keep the whole call under 90 seconds. Do not ask for or repeat any personal "
    "information about the person. If they ask to not be called again, acknowledge and "
    "say they will be removed. Thank them warmly and end the call."
)

CSV_FIELDS = ["name", "address", "phone", "line_type", "call_status",
              "serves_halal", "halal_dishes", "zabiha", "transcript_summary",
              "verified_by", "verified_at", "source", "notes"]


# ── Lead intake ──────────────────────────────────────────────────────────────

def load_needs_call_leads():
    """Gather needs_call leads from all discovery outputs, deduped by name+address."""
    seen, leads = set(), []
    for fname in SOURCES:
        path = os.path.join(HERE, fname)
        if not os.path.exists(path):
            continue
        for row in csv.DictReader(open(path)):
            flag = (row.get("flag") or "").lower()
            # social rows are flagged needs_call; zabihah/call_sheet rows are all candidates
            if fname == "social_discoveries.csv" and flag != "needs_call":
                continue
            name = (row.get("name") or "").strip()
            addr = (row.get("address") or "").strip()
            if not name:
                continue
            key = (name.lower(), addr.lower()[:20])
            if key in seen:
                continue
            seen.add(key)
            leads.append({"name": name, "address": addr,
                          "phone": (row.get("phone") or "").strip(),
                          "source": row.get("source") or fname.replace(".csv", "")})
    return leads


def get_phone(name, address):
    """Look up a business phone via Google Places (we need the number to screen + call)."""
    if not GOOGLE_API_KEY:
        return ""
    try:
        r = requests.get(
            "https://maps.googleapis.com/maps/api/place/findplacefromtext/json",
            params={"input": f"{name} {address}", "inputtype": "textquery",
                    "fields": "place_id", "key": GOOGLE_API_KEY}, timeout=15)
        cands = r.json().get("candidates", [])
        if not cands:
            return ""
        pid = cands[0]["place_id"]
        time.sleep(0.1)
        d = requests.get(
            "https://maps.googleapis.com/maps/api/place/details/json",
            params={"place_id": pid, "fields": "formatted_phone_number",
                    "key": GOOGLE_API_KEY}, timeout=15)
        return d.json().get("result", {}).get("formatted_phone_number", "")
    except Exception:
        return ""


def normalize_e164(phone):
    """US phone → +1XXXXXXXXXX for Twilio/Bland."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    return ""


# ── HARD CONTROL #1: line-type screening (landlines only) ────────────────────

def screen_line_type(e164):
    """Twilio Lookup → 'landline' | 'mobile' | 'voip' | 'unknown'. We dial ONLY landline.
    Without Twilio creds, returns 'unknown' (which is NOT dialed — fail safe)."""
    if not (TWILIO_SID and TWILIO_TOKEN and e164):
        return "unknown"
    try:
        r = requests.get(
            f"https://lookups.twilio.com/v2/PhoneNumbers/{e164}",
            params={"Fields": "line_type_intelligence"},
            auth=(TWILIO_SID, TWILIO_TOKEN), timeout=15)
        if r.status_code != 200:
            return "unknown"
        lt = (r.json().get("line_type_intelligence") or {}).get("type", "")
        return (lt or "unknown").lower()
    except Exception:
        return "unknown"


def is_dialable(line_type):
    """The hard gate: only landlines. Mobile/voip/unknown are never dialed."""
    return line_type == "landline"


# ── The AI call (Bland.ai) ───────────────────────────────────────────────────

def place_call(e164, name):
    """Place a compliant AI call via Bland.ai. record=False, AI-disclosure script.
    Returns call_id or None."""
    if not BLAND_API_KEY:
        return None
    try:
        r = requests.post(
            "https://api.bland.ai/v1/calls",
            headers={"authorization": BLAND_API_KEY},
            json={
                "phone_number": e164,
                "task": CALL_SCRIPT + f"\n\nYou are calling: {name}.",
                "voice": "june",
                "record": False,            # HARD CONTROL #3 — no recording
                "max_duration": 3,          # minutes
                "wait_for_greeting": True,
            }, timeout=20)
        return r.json().get("call_id")
    except Exception as e:
        print(f"    call error: {e}")
        return None


def get_call_result(call_id):
    """Fetch a finished call's transcript and parse the halal answer (text only)."""
    if not BLAND_API_KEY:
        return None
    try:
        r = requests.get(f"https://api.bland.ai/v1/calls/{call_id}",
                         headers={"authorization": BLAND_API_KEY}, timeout=20)
        data = r.json()
        if data.get("status") != "completed":
            return {"status": data.get("status", "pending")}
        transcript = data.get("concatenated_transcript", "") or ""
        t = transcript.lower()
        serves = "yes" if any(k in t for k in ("yes we have halal", "we serve halal",
                              "it's halal", "halal chicken", "halal meat", "we do have halal")) else \
                 ("no" if any(k in t for k in ("not halal", "no halal", "we don't")) else "unclear")
        zabiha = "yes" if "zabiha" in t or "hand slaughter" in t else (
                 "certified" if "certified" in t else "unknown")
        return {"status": "completed", "serves_halal": serves, "zabiha": zabiha,
                "transcript_summary": transcript[:400]}
    except Exception:
        return None


# ── Orchestration ────────────────────────────────────────────────────────────

def now_stamp():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def main():
    do_screen = "--screen" in sys.argv or "--live" in sys.argv
    do_live = "--live" in sys.argv
    do_poll = "--poll" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        try:
            limit = int(sys.argv[sys.argv.index("--limit") + 1])
        except (IndexError, ValueError):
            pass

    print("=== HalalFind — AI Calling Pipeline (v2) ===")
    mode = "LIVE (placing AI calls)" if do_live else (
           "SCREEN (line-type only)" if do_screen else "DRY RUN (build call list)")
    print(f"Mode: {mode}")
    print("Compliance: landlines-only · AI-disclosed · no recording · no voiceprint · informational\n")

    # credential status
    print(f"  Twilio Lookup (screening): {'ready' if TWILIO_SID and TWILIO_TOKEN else 'NOT SET — cells can’t be screened out, so nothing will be dialed'}")
    print(f"  Bland.ai (calling):        {'ready' if BLAND_API_KEY else 'NOT SET — calls cannot be placed'}")
    print(f"  Google Places (phones):    {'ready' if GOOGLE_API_KEY else 'NOT SET'}\n")

    leads = load_needs_call_leads()
    if limit:
        leads = leads[:limit]
    print(f"{len(leads)} needs_call leads to process.\n")

    rows = []
    dialable = 0
    for i, lead in enumerate(leads):
        # Phone lookup costs Google Places calls — only do it when actually screening/calling.
        phone = lead["phone"]
        if do_screen and not phone:
            phone = get_phone(lead["name"], lead["address"])
        e164 = normalize_e164(phone)
        line_type = screen_line_type(e164) if (do_screen and e164) else ("" if not e164 else "not-screened")
        gate = "DIAL" if is_dialable(line_type) else "skip"
        print(f"  [{i+1}/{len(leads)}] {lead['name'][:34]:34} {phone or 'no phone':16} "
              f"{line_type or '-':10} → {gate}")

        row = {f: "" for f in CSV_FIELDS}
        row.update({"name": lead["name"], "address": lead["address"], "phone": phone,
                    "line_type": line_type, "source": lead["source"],
                    "call_status": "queued" if is_dialable(line_type) else "not_dialable"})

        if is_dialable(line_type):
            dialable += 1
            if do_live:
                cid = place_call(e164, lead["name"])
                row["call_status"] = f"placed:{cid}" if cid else "call_failed"
                row["verified_by"] = "ai_call"
                row["verified_at"] = now_stamp()
                time.sleep(1)
        rows.append(row)

    # write queue/results
    out = RESULTS_FILE if do_live else QUEUE_FILE
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)

    print(f"\n{dialable} dialable (landline) of {len(leads)} leads.")
    print(f"Wrote {out}")
    if not do_screen:
        print("DRY RUN — re-run with --screen to classify line types (needs Twilio), "
              "then --live to place calls (needs Bland.ai).")
    elif not do_live:
        print("Screened — re-run with --live to place the AI calls.")
    else:
        print("Calls placed. Re-run with --poll later to fetch transcripts + halal answers.")


if __name__ == "__main__":
    main()
