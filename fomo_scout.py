#!/usr/bin/env python3
"""
Aniołek 😇 - automatyczna strategia alertów dla memecoinów z aplikacji Fomo.

Co robi przy każdym uruchomieniu:
  1. Sprawdza na blockchainie Solana, co właśnie kupują użytkownicy Fomo
     (i opcjonalnie "smart money" - portfele najlepszych traderów).
  2. Odrzuca ryzykowne tokeny (RugCheck) i te bez impetu (DexScreener).
  3. Wysyła alert KUP na Telegram - kupujesz ręcznie w Fomo za $2.
  4. Śledzi każdy alert i wysyła alerty SPRZEDAJ według zasad wyjścia.
  5. Raz dziennie (--summary) wysyła podsumowanie wyników strategii.

NICZEGO NIE KUPUJE ANI NIE SPRZEDAJE SAM. Nie potrzebuje klucza do portfela.

Zmienne środowiskowe:
  BITQUERY_TOKEN       - wymagany, darmowy z https://account.bitquery.io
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
    # Sygnał z Fomo
    "window_minutes": 60,          # okno liczenia zakupów
    "recent_minutes": 15,          # okno "przyspieszenia"
    "min_fomo_buyers": 8,          # min. różnych kupujących z Fomo w oknie
    "min_recent_buyers": 3,        # min. kupujących w ostatnich 15 min (impet trwa)
    "smart_buyer_bonus": 4,        # 1 smart-wallet liczy się jak 4 zwykłych
    # Bezpieczeństwo
    "min_liquidity_usd": 20_000,
    "min_fdv_usd": 100_000,
    "max_fdv_usd": 15_000_000,     # większość wielkich wzrostów startuje poniżej tego
    "min_age_minutes": 30,
    "max_rugcheck_score": 1000,
    "max_top10_holders_pct": 35,
    # Impet rynkowy
    "min_volume_h1_usd": 15_000,
    "min_buy_sell_ratio_h1": 1.15,  # więcej kupujących niż sprzedających
    "max_price_change_h1": 300,     # już +300% w godzinę = za późno
    "min_price_change_h1": -15,     # mocno spada = nie łapiemy noża
    # Wielkość i limity
    "buy_amount_usd": 2,
    "max_buy_alerts_per_day": 10,   # max $20 dziennie
    "max_buy_alerts_per_run": 3,
    # Zasady sprzedaży
    "take_profit_x": 2.0,           # przy 2x sprzedaj połowę (odzyskujesz wkład)
    "trailing_from_peak": 0.50,     # resztę sprzedaj, gdy spadnie 50% od szczytu
    "stop_loss_x": 0.40,            # przed 2x: spadek do 40% wartości = sprzedaj wszystko
    "time_stop_hours": 48,          # po 48h bez 2x i poniżej 1.2x = sprzedaj wszystko
}

FOMO_SIGNER = "AgmLJBMDCqWynYnQiPCuj9ewsNNsBJXyzoUhD9LJzN51"  # wg Bitquery, niepotwierdzony
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL = "So11111111111111111111111111111111111111112"
HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / "state.json"
SMART_FILE = HERE / "smart_wallets.txt"
BITQUERY_URL = "https://streaming.bitquery.io/graphql"

BITQUERY_QUERY = """
query ($since: DateTime, $signer: String, $exclude: [String!], $owners: [String!]) {
  Solana {
    DEXTradeByTokens(
      where: {
        Transaction: {Signer: {is: $signer}, Result: {Success: true}}
        Trade: {Side: {Type: {is: buy}}, Currency: {MintAddress: {notIn: $exclude}},
                Account: {Owner: {in: $owners}}}
        Block: {Time: {since: $since}}
      }
      orderBy: {descendingByField: "buyers"}
      limit: {count: 40}
    ) {
      Trade { Currency { Name Symbol MintAddress } }
      buyers: uniq(of: Trade_Account_Owner)
    }
  }
}
"""


# ---------------------------------------------------------------------------
# Dane
# ---------------------------------------------------------------------------
def _since(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def bitquery(token, minutes, owners=None):
    query = BITQUERY_QUERY if owners else BITQUERY_QUERY.replace(
        ",\n                Account: {Owner: {in: $owners}}", "").replace(", $owners: [String!]", "")
    variables = {"since": _since(minutes), "signer": FOMO_SIGNER, "exclude": [USDC, WSOL]}
    if owners:
        variables["owners"] = owners
    r = requests.post(BITQUERY_URL, timeout=60,
                      headers={"Authorization": f"Bearer {token}"},
                      json={"query": query, "variables": variables})
    r.raise_for_status()
    data = r.json()
    if data.get("errors"):
        raise RuntimeError(f"Bitquery: {data['errors']}")
    out = {}
    for row in data["data"]["Solana"]["DEXTradeByTokens"]:
        c = row["Trade"]["Currency"]
        out[c["MintAddress"]] = {"mint": c["MintAddress"], "symbol": c.get("Symbol") or "?",
                                 "name": c.get("Name") or "", "buyers": int(row["buyers"])}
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


def smart_wallets():
    if not SMART_FILE.exists():
        return []
    return [ln.split("#")[0].strip() for ln in SMART_FILE.read_text().splitlines()
            if ln.split("#")[0].strip()]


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
    if tok["score"] < c["min_fomo_buyers"]:
        why.append(f"słaby sygnał Fomo ({tok['score']})")
    if tok["recent"] < c["min_recent_buyers"] and tok["smart"] == 0:
        why.append(f"impet wygasa ({tok['recent']} kupujących w {c['recent_minutes']} min)")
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
        if hours >= c["time_stop_hours"] and x < 1.2:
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
    bot, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if bot and chat:
        try:
            requests.post(f"https://api.telegram.org/bot{bot}/sendMessage", timeout=30,
                          json={"chat_id": chat, "text": text, "disable_web_page_preview": True})
        except requests.RequestException as e:
            print(f"Telegram: {e}")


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


def check_buys(st, token, verbose):
    c = CONFIG
    today = datetime.now(timezone.utc).date().isoformat()
    sent_today = sum(1 for p in st["positions"].values() if p["entry_day"] == today)
    if sent_today >= c["max_buy_alerts_per_day"]:
        print("Dzienny limit alertów kupna osiągnięty.")
        return
    main = bitquery(token, c["window_minutes"])
    recent = bitquery(token, c["recent_minutes"])
    sw = smart_wallets()
    smart = bitquery(token, c["window_minutes"], owners=sw) if sw else {}
    cands = []
    for m, t in main.items():
        if m in st["positions"]:
            continue
        t["recent"] = recent.get(m, {}).get("buyers", 0)
        t["smart"] = smart.get(m, {}).get("buyers", 0)
        t["score"] = t["buyers"] + c["smart_buyer_bonus"] * t["smart"]
        if t["score"] >= c["min_fomo_buyers"]:
            cands.append(t)
    cands.sort(key=lambda t: t["score"], reverse=True)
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
        smart_txt = f" (w tym {t['smart']} smart money)" if t["smart"] else ""
        send(
            f"😇 Aniołek: 🟢 KUP {t['symbol']} za ${c['buy_amount_usd']} w Fomo\n"
            f"{t['name']}\n"
            f"Kupujący z Fomo: {t['buyers']} w 1h, {t['recent']} w 15 min{smart_txt}\n"
            f"Wycena: ${pair.get('fdv', 0):,.0f} | Płynność: ${pair['liquidity']['usd']:,.0f}\n"
            f"Zmiana 1h: {(pair.get('priceChange') or {}).get('h1')}% | "
            f"Kupna/sprzedaże 1h: {tx.get('buys')}/{tx.get('sells')}\n"
            f"RugCheck: {rc['score']} | Top10 portfeli: {rc['top10_pct']}%\n"
            f"Wyszukaj w Fomo po adresie:\n{t['mint']}\n"
            f"Wykres: {pair.get('url')}\n"
            f"Plan: przy 2x sprzedaj połowę. Dostaniesz alert SPRZEDAJ.")
        sent += 1
    print(f"[{datetime.now():%H:%M}] Fomo: {len(main)} tokenów, kandydatów {len(cands)}, alertów {sent}.")


def summary(st):
    pos = list(st["positions"].values())
    if not pos:
        send("😇 Aniołek 📊 Podsumowanie: brak alertów kupna do tej pory.")
        return
    invested = CONFIG["buy_amount_usd"] * len(pos)
    value = sum(position_value(p, p.get("last_x", 1.0)) for p in pos)
    best = max(pos, key=lambda p: p.get("peak_x", 1))
    wins = sum(1 for p in pos if position_value(p, p.get("last_x", 1.0)) > CONFIG["buy_amount_usd"])
    send(f"😇 Aniołek 📊 Podsumowanie strategii (symulacja, bez opłat Fomo)\n"
         f"Alertów kupna: {len(pos)} (otwarte: {sum(1 for p in pos if not p.get('closed'))})\n"
         f"Zainwestowane: ${invested:.2f} | Wartość teraz: ${value:.2f} "
         f"({(value / invested - 1) * 100:+.0f}%)\n"
         f"Na plusie: {wins}/{len(pos)}\n"
         f"Najlepszy: {best['symbol']} max {best.get('peak_x', 1):.1f}x\n"
         f"Uwaga: opłata Fomo przy małych zakupach to ok. $0.10 lub 2% za transakcję.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args()
    st = load_state()
    try:
        if a.summary:
            check_sells(st)
            summary(st)
        else:
            token = os.getenv("BITQUERY_TOKEN")
            if not token:
                raise SystemExit("Brak BITQUERY_TOKEN - patrz README, krok 1.")
            check_sells(st)
            check_buys(st, token, a.verbose)
    finally:
        save_state(st)


if __name__ == "__main__":
    main()
