#!/usr/bin/env python3
"""
Aniołek 😇 - automatyczna strategia alertów dla memecoinów z aplikacji Fomo.

Co robi przy każdym uruchomieniu:
  1. Pobiera z GeckoTerminal (darmowe, bez klucza) memecoiny na Solanie, które
     właśnie są najgorętsze - te same, za którymi gonią użytkownicy Fomo.
  2. Odrzuca ryzykowne tokeny (RugCheck) i te bez impetu (DexScreener).
  3. Wysyła alert KUP na Telegram - kupujesz ręcznie w Fomo za $2.
  4. Śledzi każdy alert i wysyła alerty SPRZEDAJ według zasad wyjścia.
  5. Raz dziennie (--summary) wysyła podsumowanie wyników strategii.

NICZEGO NIE KUPUJE ANI NIE SPRZEDAJE SAM. Nie potrzebuje klucza do portfela.

Zmienne środowiskowe:
  TELEGRAM_BOT_TOKEN   - opcjonalny, od @BotFather
  TELEGRAM_CHAT_ID     - opcjonalny, Twój numer czatu

Uruchomienie:
  python fomo_scout.py -v          # jeden skan (pokazuje też odrzucone)
  python fomo_scout.py --summary   # podsumowanie wyników
"""
import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# STRATEGIA - wszystkie progi w jednym miejscu
# ---------------------------------------------------------------------------
CONFIG = {
    # Sygnał popularności (GeckoTerminal, trending na Solanie)
    "trending_pages": 3,           # 3 strony x 20 = 60 najgorętszych pul
    "min_buyers_h1": 150,          # min. różnych kupujących w ostatniej godzinie
    "min_recent_buyers": 25,       # min. kupujących w ostatnich 15 min (impet trwa)
    # Bezpieczeństwo
    "min_liquidity_usd": 50_000,
    "min_fdv_usd": 300_000,
    "max_fdv_usd": 15_000_000,     # większość wielkich wzrostów startuje poniżej tego
    "min_age_minutes": 30,
    "max_rugcheck_score": 1000,
    "max_top10_holders_pct": 35,
    # Impet rynkowy
    "min_volume_h1_usd": 15_000,
    "min_buy_sell_ratio_h1": 1.30,  # wyraźnie więcej kupujących niż sprzedających
    "max_price_change_h1": 100,     # już +100% w godzinę = za późno, nie gonimy
    "min_price_change_h1": -15,     # mocno spada = nie łapiemy noża
    # Wielkość i limity
    "buy_amount_usd": 2,
    "max_buy_alerts_per_day": 5,    # max $10 dziennie - tylko najpewniejsze
    "max_buy_alerts_per_run": 3,
    # Zasady sprzedaży
    "take_profit_x": 1.5,           # przy 1.5x sprzedaj połowę (wiele monet nie dochodzi do 2x)
    "breakeven_arm_x": 1.3,         # gdy raz dojdzie do 1.3x, nie pozwalamy zejść na minus
    "trailing_from_peak": 0.35,     # resztę sprzedaj, gdy spadnie 35% od szczytu
    "stop_loss_x": 0.70,            # spadek o 30% = sprzedaj wszystko
    "time_stop_hours": 24,          # po 24h bez wzrostu = sprzedaj wszystko
    "copycat_days": 3,              # pomijaj podróbki: ta sama nazwa w ciągu 3 dni
}

HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / "state.json"
GECKO = "https://api.geckoterminal.com/api/v2/networks/solana/trending_pools"
SKIP_MINTS = {"So11111111111111111111111111111111111111112",
              "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
              "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}


# ---------------------------------------------------------------------------
# Dane
# ---------------------------------------------------------------------------
def trending():
    """Najgorętsze pule na Solanie: mint -> liczba kupujących 1h i 15 min."""
    out = {}
    for page in range(1, CONFIG["trending_pages"] + 1):
        r = requests.get(GECKO, params={"page": page, "duration": "1h"}, timeout=30,
                         headers={"Accept": "application/json"})
        r.raise_for_status()
        for pool in r.json().get("data", []):
            a = pool["attributes"]
            mint = pool["relationships"]["base_token"]["data"]["id"].split("_", 1)[1]
            if mint in SKIP_MINTS:
                continue
            tx = a.get("transactions") or {}
            buyers = (tx.get("h1") or {}).get("buyers") or 0
            recent = (tx.get("m15") or {}).get("buyers") or 0
            name = a.get("name", "")
            if mint not in out or buyers > out[mint]["buyers"]:
                out[mint] = {"mint": mint, "symbol": name.split(" / ")[0], "name": name,
                             "buyers": buyers, "recent": recent}
        time.sleep(2)  # limit GeckoTerminal: 30 zapytań/min
    return out


def dexscreener(mints):
    best = {}
    mints = list(mints)
    for i in range(0, len(mints), 30):
        r = requests.get("https://api.dexscreener.com/tokens/v1/solana/" + ",".join(mints[i:i + 30]),
                         timeout=30)
        r.raise_for_status()
        for p in r.json() or []:
            m = p["baseToken"]["address"]
            liq = (p.get("liquidity") or {}).get("usd") or 0
            if m not in best or liq > ((best[m].get("liquidity") or {}).get("usd") or 0):
                best[m] = p
    return best


def rugcheck(mint):
    try:
        r = requests.get(f"https://api.rugcheck.xyz/v1/tokens/{mint}/report", timeout=30)
        if r.status_code != 200:
            return None
        rep = r.json()
        top10 = sum(h.get("pct", 0) for h in (rep.get("topHolders") or [])[:10])
        return {"score": rep.get("score"), "mint_authority": rep.get("mintAuthority"),
                "freeze_authority": rep.get("freezeAuthority"), "top10_pct": round(top10, 1),
                "rugged": rep.get("rugged", False)}
    except requests.RequestException:
        return None


# ---------------------------------------------------------------------------
# Strategia
# ---------------------------------------------------------------------------
def price(pair):
    try:
        return float(pair.get("priceUsd") or 0)
    except (TypeError, ValueError):
        return 0.0


def evaluate(tok, pair, rc):
    """Zwraca (ok, powody_odrzucenia)."""
    c, why = CONFIG, []
    if tok["buyers"] < c["min_buyers_h1"]:
        why.append(f"za mało kupujących ({tok['buyers']}/h)")
    if tok["recent"] < c["min_recent_buyers"]:
        why.append(f"impet wygasa ({tok['recent']} kupujących w 15 min)")
    if not pair or price(pair) <= 0:
        return False, why + ["brak danych rynkowych"]
    liq = (pair.get("liquidity") or {}).get("usd") or 0
    fdv = pair.get("fdv") or 0
    age = (time.time() * 1000 - (pair.get("pairCreatedAt") or 0)) / 60000
    vol = (pair.get("volume") or {}).get("h1") or 0
    ch = (pair.get("priceChange") or {}).get("h1")
    tx = (pair.get("txns") or {}).get("h1") or {}
    ratio = (tx.get("buys") or 0) / max(tx.get("sells") or 0, 1)
    if liq < c["min_liquidity_usd"]:
        why.append(f"niska płynność (${liq:,.0f})")
    if not c["min_fdv_usd"] <= fdv <= c["max_fdv_usd"]:
        why.append(f"wycena poza zakresem (${fdv:,.0f})")
    if age < c["min_age_minutes"]:
        why.append(f"za młody ({age:.0f} min)")
    if vol < c["min_volume_h1_usd"]:
        why.append(f"mały wolumen (${vol:,.0f}/h)")
    if ratio < c["min_buy_sell_ratio_h1"]:
        why.append(f"przewaga sprzedających ({ratio:.2f})")
    if ch is not None and ch > c["max_price_change_h1"]:
        why.append(f"już urósł {ch}% w 1h - za późno")
    if ch is not None and ch < c["min_price_change_h1"]:
        why.append(f"spada {ch}% w 1h")
    if not rc:
        why.append("brak raportu RugCheck")
    else:
        if rc["rugged"]:
            why.append("RugCheck: rug")
        if rc["mint_authority"]:
            why.append("można dodrukować tokeny")
        if rc["freeze_authority"]:
            why.append("można zamrozić tokeny")
        if rc["score"] is not None and rc["score"] > c["max_rugcheck_score"]:
            why.append(f"ryzyko RugCheck {rc['score']}")
        if rc["top10_pct"] > c["max_top10_holders_pct"]:
            why.append(f"10 portfeli ma {rc['top10_pct']}%")
    return not why, why


def sell_signal(pos, p):
    """Zwraca (akcja, opis) albo None. Aktualizuje szczyt."""
    c = CONFIG
    x = p / pos["entry_price"]
    pos["peak_x"] = max(pos.get("peak_x", 1.0), x)
    hours = (time.time() - pos["entry_ts"]) / 3600
    if pos["stage"] == 0:
        if x >= c["take_profit_x"]:
            return "half", f"urósł {x:.1f}x. Sprzedaj POŁOWĘ - odzyskujesz wkład, reszta gra za darmo."
        if x <= c["stop_loss_x"]:
            return "all", f"spadł do {x:.2f}x. Sprzedaj WSZYSTKO (stop-loss)."
        if pos["peak_x"] >= c["breakeven_arm_x"] and x <= 1.0:
            return "all", (f"doszedł do {pos['peak_x']:.2f}x i wrócił do ceny zakupu. "
                           f"Sprzedaj WSZYSTKO, zanim zejdzie na minus.")
        if hours >= c["time_stop_hours"] and x < 1.15:
            return "all", f"{hours:.0f}h bez wzrostu ({x:.2f}x). Sprzedaj WSZYSTKO, uwolnij środki."
    elif pos["stage"] == 1 and x <= pos["peak_x"] * (1 - c["trailing_from_peak"]):
        return "all", (f"spadł o {c['trailing_from_peak']:.0%} od szczytu ({pos['peak_x']:.1f}x → "
                       f"{x:.1f}x). Sprzedaj RESZTĘ.")
    return None


# ---------------------------------------------------------------------------
# Wyniki (symulacja: każdy alert = $2, zasady wyjścia wykonane dokładnie)
# ---------------------------------------------------------------------------
def position_value(pos, x_now):
    b = CONFIG["buy_amount_usd"]
    if pos["stage"] == 0:
        return b * (pos["exit_x"] if pos.get("closed") else x_now)
    half = b / 2 * pos["half_x"]
    rest = b / 2 * (pos["exit_x"] if pos.get("closed") else x_now)
    return half + rest


# ---------------------------------------------------------------------------
# Wysyłka i stan
# ---------------------------------------------------------------------------
def send(text):
    print(text + "\n")
    bot = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    chat = (os.getenv("TELEGRAM_CHAT_ID") or "").strip()
    if bot and chat:
        try:
            r = requests.post(f"https://api.telegram.org/bot{bot}/sendMessage", timeout=30,
                              json={"chat_id": chat, "text": text,
                                    "disable_web_page_preview": True})
            ok = r.ok and r.json().get("ok")
            print("Telegram: wysłano" if ok else f"Telegram BŁĄD: {r.status_code} {r.text[:200]}")
        except requests.RequestException as e:
            print(f"Telegram BŁĄD: {e}")


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"positions": {}, "rejected_seen": {}}


def save_state(st):
    STATE_FILE.write_text(json.dumps(st, indent=1, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Przebiegi
# ---------------------------------------------------------------------------
def check_sells(st):
    open_pos = {m: p for m, p in st["positions"].items() if not p.get("closed")}
    if not open_pos:
        return
    pairs = dexscreener(open_pos)
    for m, pos in open_pos.items():
        pair = pairs.get(m)
        p = price(pair) if pair else 0
        if p <= 0:
            continue
        sig = sell_signal(pos, p)
        pos["last_x"] = p / pos["entry_price"]
        if not sig:
            continue
        action, why = sig
        x = p / pos["entry_price"]
        if action == "half":
            pos["stage"], pos["half_x"] = 1, x
        else:
            pos["closed"], pos["exit_x"] = True, x
        send(f"😇 Aniołek: 💰 SPRZEDAJ {pos['symbol']}: {why}\n"
             f"Wartość Twoich $2 teraz: ok. ${position_value(pos, x):.2f}\n"
             f"Adres: {m}")


def check_buys(st, verbose):
    c = CONFIG
    today = datetime.now(timezone.utc).date().isoformat()
    sent_today = sum(1 for p in st["positions"].values() if p["entry_day"] == today)
    if sent_today >= c["max_buy_alerts_per_day"]:
        print("Dzienny limit alertów kupna osiągnięty.")
        return
    main = trending()
    # podróbki: ta sama nazwa kilka razy na liście albo już alertowana w ostatnich dniach
    names = {}
    for t in main.values():
        names[t["symbol"].upper()] = names.get(t["symbol"].upper(), 0) + 1
    recent_names = {p["symbol"].upper() for p in st["positions"].values()
                    if time.time() - p["entry_ts"] < c["copycat_days"] * 86400}
    cands = []
    for m, t in main.items():
        if m in st["positions"] or t["buyers"] < c["min_buyers_h1"]:
            continue
        sym = t["symbol"].upper()
        if names[sym] > 1 or sym in recent_names:
            if verbose:
                print(f"✗ {t['symbol']}: możliwa podróbka (ta sama nazwa)")
            continue
        cands.append(t)
    cands.sort(key=lambda t: t["buyers"], reverse=True)
    pairs = dexscreener([t["mint"] for t in cands]) if cands else {}
    sent = 0
    for t in cands:
        if sent >= c["max_buy_alerts_per_run"] or sent_today + sent >= c["max_buy_alerts_per_day"]:
            break
        pair = pairs.get(t["mint"])
        rc = rugcheck(t["mint"])
        ok, why = evaluate(t, pair, rc)
        if not ok:
            if verbose:
                print(f"✗ {t['symbol']}: " + "; ".join(why))
            continue
        p = price(pair)
        st["positions"][t["mint"]] = {
            "symbol": t["symbol"], "entry_price": p, "entry_ts": time.time(),
            "entry_day": today, "stage": 0, "peak_x": 1.0}
        tx = (pair.get("txns") or {}).get("h1") or {}
        send(
            f"😇 Aniołek: 🟢 KUP {t['symbol']} za ${c['buy_amount_usd']} w Fomo\n"
            f"{t['name']}\n"
            f"Kupujący: {t['buyers']} w 1h, {t['recent']} w 15 min\n"
            f"Wycena: ${pair.get('fdv', 0):,.0f} | Płynność: ${pair['liquidity']['usd']:,.0f}\n"
            f"Zmiana 1h: {(pair.get('priceChange') or {}).get('h1')}% | "
            f"Kupna/sprzedaże 1h: {tx.get('buys')}/{tx.get('sells')}\n"
            f"RugCheck: {rc['score']} | Top10 portfeli: {rc['top10_pct']}%\n"
            f"Wyszukaj w Fomo po adresie:\n{t['mint']}\n"
            f"Wykres: {pair.get('url')}\n"
            f"Plan: przy 1.5x sprzedaj połowę, przy -30% wszystko. Dostaniesz alert SPRZEDAJ.")
        sent += 1
    print(f"[{datetime.now():%H:%M}] Trending: {len(main)} tokenów, kandydatów {len(cands)}, alertów {sent}.")


def summary(st):
    pos = list(st["positions"].values())
    if not pos:
        send("😇 Aniołek 📊 Podsumowanie: brak alertów kupna do tej pory.")
        return
    invested = CONFIG["buy_amount_usd"] * len(pos)
    value = sum(position_value(p, p.get("last_x", 1.0)) for p in pos)
    best = max(pos, key=lambda p: p.get("peak_x", 1))
    wins = sum(1 for p in pos if position_value(p, p.get("last_x", 1.0)) > CONFIG["buy_amount_usd"])
    trades = len(pos) + sum(1 for p in pos if p.get("closed")) + sum(1 for p in pos if p["stage"] == 1)
    fees = trades * 0.10  # szacunek: ok. $0.10 za transakcję w Fomo
    net = value - fees
    send(f"😇 Aniołek 📊 Podsumowanie (nowe zasady od 11.12)\n"
         f"Alertów kupna: {len(pos)} (otwarte: {sum(1 for p in pos if not p.get('closed'))})\n"
         f"Zainwestowane: ${invested:.2f} | Wartość teraz: ${value:.2f} "
         f"({(value / invested - 1) * 100:+.0f}%)\n"
         f"Po szacowanych opłatach Fomo (${fees:.2f}): ${net:.2f} ({(net / invested - 1) * 100:+.0f}%)\n"
         f"Na plusie: {wins}/{len(pos)}\n"
         f"Najlepszy: {best['symbol']} max {best.get('peak_x', 1):.1f}x")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--sells-only", action="store_true", help="tylko sprawdź alerty SPRZEDAJ")
    a = ap.parse_args()
    st = load_state()
    if st.get("strategy") != 2:  # wyniki starej strategii odkładamy do archiwum
        st.setdefault("archive_v1", {}).update(st["positions"])
        st["positions"], st["strategy"] = {}, 2
    try:
        if a.summary:
            check_sells(st)
            summary(st)
        elif a.sells_only:
            check_sells(st)
        else:
            check_sells(st)
            check_buys(st, a.verbose)
            today = datetime.now(timezone.utc).date().isoformat()
            if datetime.now(timezone.utc).hour >= 19 and st.get("last_summary") != today:
                summary(st)  # codziennie ok. 20:00 czasu polskiego
                st["last_summary"] = today
    finally:
        save_state(st)


if __name__ == "__main__":
    main()
