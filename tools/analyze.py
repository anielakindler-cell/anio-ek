"""Analiza wyników: cechy tokenów w chwili alertu vs wynik."""
import json, time, requests
st = json.load(open("state.json"))
mints = list(st["positions"])
pairs = {}
for i in range(0, len(mints), 30):
    r = requests.get("https://api.dexscreener.com/tokens/v1/solana/" + ",".join(mints[i:i+30]), timeout=30)
    for p in r.json() or []:
        m = p["baseToken"]["address"]; liq = (p.get("liquidity") or {}).get("usd") or 0
        if m not in pairs or liq > ((pairs[m].get("liquidity") or {}).get("usd") or 0):
            pairs[m] = p
out = []
for m, pos in st["positions"].items():
    p = pairs.get(m, {})
    rc = {}
    try:
        rr = requests.get(f"https://api.rugcheck.xyz/v1/tokens/{m}/report", timeout=30)
        if rr.ok: rc = rr.json()
    except Exception: pass
    time.sleep(1)
    lp = [ (mk.get("lp") or {}).get("lpLockedPct") for mk in (rc.get("markets") or [])[:1]]
    out.append({
        "sym": pos["symbol"], "mint": m[-6:], "peak": round(pos.get("peak_x",1),2),
        "exit": round(pos.get("exit_x", pos.get("last_x",1)) or 0,3), "stage": pos["stage"],
        "age_h_at_entry": round((pos["entry_ts"]*1000 - (p.get("pairCreatedAt") or 0))/3.6e6,1) if p else None,
        "dex": p.get("dexId"), "quote": (p.get("quoteToken") or {}).get("symbol"),
        "rugged": rc.get("rugged"), "lp_locked": lp[0] if lp else None,
        "insiders": rc.get("graphInsidersDetected"), "creator_bal": rc.get("creatorBalance"),
        "risks": [x.get("name") for x in rc.get("risks") or []][:6],
        "socials": len(((p.get("info") or {}).get("socials")) or []),
        "websites": len(((p.get("info") or {}).get("websites")) or []),
    })
for o in sorted(out, key=lambda o: o["exit"]):
    print(json.dumps(o, ensure_ascii=False))
