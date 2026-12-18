#!/usr/bin/env python3
"""Portfoy Kokpiti - Otomatik Piyasa, TEFAS, TCMB, Kuresel Haber ve Gemini AI Ajani.

Modlar:
  python fetch_data.py --mode full    (TEFAS + TCMB + CoinGecko + FNG + RSS + Takvim + AI)
  python fetch_data.py --mode market  (TCMB + CoinGecko + FNG + RSS + Takvim + AI; TEFAS korunur)
  python fetch_data.py --mode tefas   (Sadece TEFAS + history.json guncellemesi)
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import math
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import requests

TZ_TR = datetime.timezone(datetime.timedelta(hours=3))
BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data.json"
HISTORY_PATH = BASE_DIR / "history.json"
FUNDS_PATH = BASE_DIR / "funds.json"

DEFAULT_TRACKED_FUNDS = [
    "GPN", "TP2", "AAL", "PPN", "TI1", "MAC", "IIH", "AFA",
    "YAS", "IPB", "KPC", "ZBJ", "NJR", "TAU", "TLY",
]

COINGECKO_IDS = [
    "pax-gold", "bitcoin", "ethereum", "tether", "usd-coin",
    "binancecoin", "solana", "ripple", "dogecoin", "avalanche-2",
    "verge", "cardano", "tron", "chainlink", "sui",
]

RSS_FEEDS = [
    {"source": "CNBC Economy", "region": "global", "url": "https://www.cnbc.com/id/20910258/device/rss/rss.html", "limit": 5},
    {"source": "CNBC World", "region": "global", "url": "https://www.cnbc.com/id/100727362/device/rss/rss.html", "limit": 4},
    {"source": "GoldSeek", "region": "gold", "url": "https://news.goldseek.com/newsRSS.xml", "limit": 4},
    {"source": "World Gold Council", "region": "gold", "url": "https://www.gold.org/rss.xml", "limit": 3},
    {"source": "CoinDesk", "region": "crypto", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/", "limit": 4},
    {"source": "Cointelegraph", "region": "crypto", "url": "https://cointelegraph.com/rss", "limit": 4},
    {"source": "Bloomberg HT", "region": "turkey", "url": "https://www.bloomberght.com/rss/tum-haberler.xml", "limit": 4},
]

GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
MAX_HISTORY_DAYS = 365
HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; PortfoyKokpitiBot/1.0; +https://github.com/KartonBardak13/Portfoy-kokpiti)",
    "Accept": "application/json, application/xml, text/xml;q=0.9, */*;q=0.8",
}


def now_tr() -> datetime.datetime:
    return datetime.datetime.now(TZ_TR)


def is_valid_pos_num(val: Any, min_val: float = 0.0, max_val: float = 1e12) -> bool:
    try:
        f = float(val)
        return math.isfinite(f) and f > min_val and f < max_val
    except (TypeError, ValueError):
        return False


def safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def load_json_safe(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        print(f"[WARN] {path.name} okunamadi, varsayilan kullaniliyor: {exc}")
        return default


def write_json_atomic(path: Path, payload: Any, compact: bool = False) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        if compact:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def load_tracked_funds() -> list[str]:
    cfg = load_json_safe(FUNDS_PATH, {})
    raw = cfg.get("funds") if isinstance(cfg, dict) else None
    if not isinstance(raw, list) or not raw:
        return list(DEFAULT_TRACKED_FUNDS)
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        code = str(item).strip().upper()
        if re.fullmatch(r"[A-Z0-9]{2,6}", code) and code not in seen:
            seen.add(code)
            cleaned.append(code)
    return cleaned or list(DEFAULT_TRACKED_FUNDS)


def clean_text(raw: str | None, max_len: int = 220) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    no_tags = re.sub(r"<[^>]+>", " ", unescaped)
    normalized = re.sub(r"\s+", " ", no_tags).strip()
    return normalized[:max_len]


def sanitize_url(url: str | None) -> str:
    if not url:
        return ""
    u = url.strip()
    if u.startswith("https://") or u.startswith("http://"):
        return u
    return ""


def trim_history_series(series: dict[str, float], limit: int = MAX_HISTORY_DAYS) -> dict[str, float]:
    valid_items = [(k, v) for k, v in series.items() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(k)) and is_valid_pos_num(v)]
    valid_items.sort(key=lambda kv: kv[0])
    return dict(valid_items[-limit:])


# ---------------------------------------------------------------------------
# 1. TCMB Spot USD/TRY & EUR/TRY
# ---------------------------------------------------------------------------
def fetch_tcmb_fx() -> dict[str, Any]:
    url = "https://www.tcmb.gov.tr/kurlar/today.xml"
    resp = requests.get(url, headers=HTTP_HEADERS, timeout=20)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)

    date_attr = root.attrib.get("Tarih") or ""
    fx_date = now_tr().strftime("%Y-%m-%d")
    if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", date_attr):
        dd, mm, yyyy = date_attr.split(".")
        fx_date = f"{yyyy}-{mm}-{dd}"

    rates: dict[str, float] = {}
    for code in ("USD", "EUR"):
        node = root.find(f"./Currency[@CurrencyCode='{code}']")
        if node is None:
            continue
        selling_txt = (node.findtext("ForexSelling") or "").strip() or (node.findtext("BanknoteSelling") or "").strip()
        selling_txt = selling_txt.replace(",", ".")
        val = safe_float(selling_txt, 0.0)
        if is_valid_pos_num(val, min_val=1.0, max_val=500.0):
            rates[code] = round(val, 4)

    if "USD" not in rates or "EUR" not in rates:
        raise ValueError(f"TCMB XML icinden USD/EUR ayristirilamadi: {rates}")

    return {
        "usdTry": rates["USD"],
        "eurTry": rates["EUR"],
        "date": fx_date,
        "source": "TCMB",
    }


# ---------------------------------------------------------------------------
# 2. CoinGecko Markets (Crypto + PAXG + USDT/TRY)
# ---------------------------------------------------------------------------
def fetch_coingecko_markets() -> tuple[dict[str, dict[str, Any]], float | None]:
    ids_str = ",".join(COINGECKO_IDS)
    url = (
        "https://api.coingecko.com/api/v3/coins/markets"
        f"?vs_currency=try&ids={ids_str}"
        "&order=market_cap_desc&per_page=50&page=1"
        "&sparkline=false&price_change_percentage=24h,7d,30d,1y"
    )
    resp = requests.get(url, headers=HTTP_HEADERS, timeout=25)
    resp.raise_for_status()
    rows = resp.json()
    if not isinstance(rows, list) or not rows:
        raise ValueError("CoinGecko bos liste dondurdu.")

    markets: dict[str, dict[str, Any]] = {}
    usdt_try: float | None = None
    for item in rows:
        cg_id = str(item.get("id") or "").strip()
        price = item.get("current_price")
        if not cg_id or not is_valid_pos_num(price, min_val=0.0, max_val=1e11):
            continue
        p_float = float(price)
        markets[cg_id] = {
            "id": cg_id,
            "symbol": str(item.get("symbol") or "").upper(),
            "name": str(item.get("name") or cg_id),
            "price": round(p_float, 6 if p_float < 10 else 2),
            "1d": round(safe_float(item.get("price_change_percentage_24h_in_currency")), 2),
            "7d": round(safe_float(item.get("price_change_percentage_7d_in_currency")), 2),
            "30d": round(safe_float(item.get("price_change_percentage_30d_in_currency")), 2),
            "1y": round(safe_float(item.get("price_change_percentage_1y_in_currency")), 2),
        }
        if cg_id == "tether" and is_valid_pos_num(p_float, min_val=1.0, max_val=500.0):
            usdt_try = round(p_float, 4)

    if len(markets) < 3:
        raise ValueError("CoinGecko cok az veri dondurdu.")
    return markets, usdt_try


# ---------------------------------------------------------------------------
# 3. Alternative.me Fear & Greed Index
# ---------------------------------------------------------------------------
def fetch_fng() -> dict[str, Any]:
    resp = requests.get("https://api.alternative.me/fng/?limit=1", headers=HTTP_HEADERS, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    val = int(data["data"][0]["value"])
    if not (0 <= val <= 100):
        raise ValueError(f"Gecersiz FNG degeri: {val}")
    if val <= 24:
        label = "Aşırı Korku"
    elif val <= 44:
        label = "Korku"
    elif val <= 55:
        label = "Nötr"
    elif val <= 74:
        label = "Açgözlülük"
    else:
        label = "Aşırı Açgözlülük"
    return {"value": val, "label": label}


# ---------------------------------------------------------------------------
# 4. TEFAS (Yeni 2026 Resmi JSON API - pytefas==0.4.1)
# ---------------------------------------------------------------------------
def previous_weekdays(start_date: datetime.date, count: int = 8) -> list[datetime.date]:
    days: list[datetime.date] = []
    cur = start_date
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur)
        cur -= datetime.timedelta(days=1)
    return days


def df_to_fund_map(df: Any) -> dict[str, dict[str, Any]]:
    import pandas as pd  # noqa: PLC0415

    result: dict[str, dict[str, Any]] = {}
    if df is None or df.empty:
        return result
    for _, row in df.iterrows():
        code = str(row.get("fund_code") or "").strip().upper()
        price = row.get("price")
        if not code or not is_valid_pos_num(price, min_val=0.0, max_val=1e9):
            continue
        date_str = str(row.get("date") or "")[:10]
        name = clean_text(str(row.get("fund_name") or code), 64)
        kind = str(row.get("kind") or "YAT").strip().upper()
        p_size = safe_float(row.get("portfolio_size"), 0.0) if pd.notna(row.get("portfolio_size")) else None
        inv_cnt = int(safe_float(row.get("investor_count"), 0.0)) if pd.notna(row.get("investor_count")) else None
        result[code] = {
            "code": code,
            "name": name,
            "kind": kind,
            "date": date_str,
            "price": round(float(price), 6),
            "portfolio_size": round(p_size, 2) if p_size is not None else None,
            "investor_count": inv_cnt,
        }
    return result


def fetch_tefas_all(tracked_codes: list[str]) -> tuple[dict[str, dict[str, Any]], dict[str, list[Any]], str]:
    from pytefas import Crawler  # noqa: PLC0415

    crawler = Crawler(timeout=45, max_retry=4)
    candidates = previous_weekdays(now_tr().date(), count=8)

    latest_date: datetime.date | None = None
    latest_map: dict[str, dict[str, Any]] = {}

    for d in candidates:
        d_str = d.strftime("%Y-%m-%d")
        print(f"[INFO] TEFAS YAT sorgulaniyor: {d_str}")
        try:
            df = crawler.fetch(d_str, columns="info", kind="YAT")
            parsed = df_to_fund_map(df)
            if len(parsed) >= 50:
                latest_date = d
                latest_map = parsed
                print(f"[INFO] TEFAS YAT bulundu: {d_str} ({len(parsed)} fon)")
                break
        except Exception as exc:
            print(f"[WARN] TEFAS {d_str} denemesi basarisiz: {exc}")
        time.sleep(10.5)

    if not latest_date or not latest_map:
        raise RuntimeError("TEFAS YAT verisi son 8 is gunu icinde alinamadi.")

    prev_map: dict[str, dict[str, Any]] = {}
    prev_candidates = [d for d in candidates if d < latest_date][:4]
    for pd_date in prev_candidates:
        time.sleep(10.5)
        pd_str = pd_date.strftime("%Y-%m-%d")
        print(f"[INFO] TEFAS onceki is gunu sorgulaniyor: {pd_str}")
        try:
            df_prev = crawler.fetch(pd_str, columns="info", kind="YAT")
            parsed_prev = df_to_fund_map(df_prev)
            if len(parsed_prev) >= 50:
                prev_map = parsed_prev
                print(f"[INFO] TEFAS onceki gun bulundu: {pd_str} ({len(parsed_prev)} fon)")
                break
        except Exception as exc:
            print(f"[WARN] TEFAS onceki gun {pd_str} alinamadi: {exc}")

    # Tracked listede olup YAT icinde bulunmayan kodlari BYF / EMK'de ara
    missing_tracked = [c for c in tracked_codes if c not in latest_map]
    latest_str = latest_date.strftime("%Y-%m-%d")
    for code in missing_tracked[:6]:
        for kind in ("BYF", "EMK"):
            time.sleep(10.5)
            try:
                df_extra = crawler.fetch(latest_str, columns="info", kind=kind, fund_code=code)
                parsed_extra = df_to_fund_map(df_extra)
                if code in parsed_extra:
                    latest_map[code] = parsed_extra[code]
                    print(f"[INFO] TEFAS {code} ({kind}) bulundu.")
                    break
            except Exception as exc:
                print(f"[WARN] TEFAS {code} ({kind}) hatasi: {exc}")

    # Kompakt all_funds: code -> [price, date, daily_pct, short_name]
    all_funds: dict[str, list[Any]] = {}
    detailed_tracked: dict[str, dict[str, Any]] = {}
    tracked_set = set(tracked_codes)

    for code in sorted(latest_map.keys()):
        item = latest_map[code]
        prev_item = prev_map.get(code)
        daily_pct = 0.0
        if prev_item and is_valid_pos_num(prev_item["price"]):
            daily_pct = round(((item["price"] - prev_item["price"]) / prev_item["price"]) * 100.0, 3)

        all_funds[code] = [
            item["price"],
            item["date"],
            daily_pct,
            clean_text(item["name"], 48),
        ]
        if code in tracked_set:
            detailed_tracked[code] = {
                "code": code,
                "name": item["name"],
                "kind": item["kind"],
                "price": item["price"],
                "date": item["date"],
                "daily_pct": daily_pct,
                "portfolio_size": item["portfolio_size"],
                "investor_count": item["investor_count"],
            }

    return detailed_tracked, all_funds, latest_str


# ---------------------------------------------------------------------------
# 5. Kuresel RSS Haber Akislari
# ---------------------------------------------------------------------------
def parse_rss_xml(xml_bytes: bytes, source: str, region: str, limit: int) -> list[dict[str, str]]:
    root = ET.fromstring(xml_bytes)
    items: list[dict[str, str]] = []

    # RSS 2.0
    for node in root.findall(".//item")[: limit * 2]:
        title = clean_text(node.findtext("title"), 160)
        link = sanitize_url(node.findtext("link"))
        pub = clean_text(node.findtext("pubDate"), 40)
        if title and link:
            items.append({"source": source, "region": region, "title": title, "link": link, "published": pub})
        if len(items) >= limit:
            return items

    # Atom fallback
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//atom:entry", ns)[: limit * 2]:
        title = clean_text(entry.findtext("atom:title", namespaces=ns), 160)
        link_el = entry.find("atom:link", ns)
        link = sanitize_url(link_el.attrib.get("href") if link_el is not None else "")
        pub = clean_text(entry.findtext("atom:updated", namespaces=ns) or entry.findtext("atom:published", namespaces=ns), 40)
        if title and link:
            items.append({"source": source, "region": region, "title": title, "link": link, "published": pub})
        if len(items) >= limit:
            return items

    return items


def fetch_news_feeds() -> tuple[list[dict[str, str]], list[str]]:
    collected: list[dict[str, str]] = []
    seen_titles: set[str] = set()
    errors: list[str] = []
    gold_ok = False

    for feed in RSS_FEEDS:
        if feed["source"] == "World Gold Council" and gold_ok:
            continue
        try:
            resp = requests.get(feed["url"], headers=HTTP_HEADERS, timeout=14)
            resp.raise_for_status()
            parsed = parse_rss_xml(resp.content, feed["source"], feed["region"], feed["limit"])
            if feed["region"] == "gold" and parsed:
                gold_ok = True
            for art in parsed:
                key = art["title"].lower()[:70]
                if key not in seen_titles:
                    seen_titles.add(key)
                    collected.append(art)
        except Exception as exc:
            errors.append(f"{feed['source']}: {exc}")
            print(f"[WARN] RSS alinamadi ({feed['source']}): {exc}")

    return collected, errors


# ---------------------------------------------------------------------------
# 6. Forex Factory Haftalik Ekonomik Takvim
# ---------------------------------------------------------------------------
def fetch_economic_calendar() -> list[dict[str, str]]:
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
    resp.raise_for_status()
    ctype = (resp.headers.get("Content-Type") or "").lower()
    text_body = resp.text.lstrip()
    if "text/html" in ctype or not text_body.startswith("["):
        raise ValueError("Takvim kaynagi rate-limit/HTML dondu.")

    raw_events = resp.json()
    if not isinstance(raw_events, list):
        raise ValueError("Gecersiz takvim JSON yapisi.")

    today_utc = datetime.datetime.now(datetime.timezone.utc).date()
    events: list[dict[str, str]] = []
    for ev in raw_events:
        impact = str(ev.get("impact") or "").strip()
        country = str(ev.get("country") or "").strip().upper()
        if impact == "High" or (country == "TRY" and impact in ("Medium", "High")):
            date_iso = str(ev.get("date") or "")[:19]
            try:
                ev_date = datetime.date.fromisoformat(date_iso[:10])
                if ev_date < today_utc:
                    continue
            except ValueError:
                continue
            events.append({
                "date": date_iso,
                "country": country,
                "impact": impact,
                "title": clean_text(str(ev.get("title") or ""), 120),
                "forecast": clean_text(str(ev.get("forecast") or ""), 30),
                "previous": clean_text(str(ev.get("previous") or ""), 30),
            })

    events.sort(key=lambda e: e["date"])
    return events[:12]


# ---------------------------------------------------------------------------
# 7. Hibrit Kuresel Piyasa Ozeti (Gemini Flash + Fallback)
# ---------------------------------------------------------------------------
def build_rule_based_summary(
    fx: dict[str, Any],
    markets: dict[str, Any],
    tefas: dict[str, Any],
    fng: dict[str, Any],
    calendar: list[dict[str, str]],
) -> dict[str, Any]:
    bullets: list[dict[str, str]] = []

    usd_try = fx.get("usdTry")
    eur_try = fx.get("eurTry")
    if is_valid_pos_num(usd_try):
        fx_txt = f"TCMB spot USD/TRY {usd_try:.2f} ₺"
        if is_valid_pos_num(eur_try):
            fx_txt += f", EUR/TRY {eur_try:.2f} ₺"
        if fx.get("stale"):
            fx_txt += " (önceki kayıt korundu)"
        bullets.append({"tag": "Döviz", "text": fx_txt + "."})

    paxg = markets.get("pax-gold")
    if paxg and is_valid_pos_num(paxg.get("price")):
        gram_try = paxg["price"] / 31.1034768
        bullets.append({
            "tag": "Altın",
            "text": f"PAXG ons {paxg['price']:,.0f} ₺ (gram ~{gram_try:,.0f} ₺) • günlük %{paxg.get('1d', 0):+.2f}, 30 günlük %{paxg.get('30d', 0):+.2f}."
            .replace(",", "."),
        })

    btc = markets.get("bitcoin")
    if btc and is_valid_pos_num(btc.get("price")):
        bullets.append({
            "tag": "Kripto",
            "text": f"Bitcoin günlük %{btc.get('1d', 0):+.2f} (7g %{btc.get('7d', 0):+.2f}) • Korku & Açgözlülük: {fng.get('value', '-')}/100 ({fng.get('label', '-')}).",
        })

    if "GPN" in tefas and is_valid_pos_num(tefas["GPN"].get("price")):
        g = tefas["GPN"]
        bullets.append({
            "tag": "TEFAS",
            "text": f"GPN son fiyat {g['price']:.6f} ₺ ({g.get('date', '')}, günlük %{g.get('daily_pct', 0):+.3f}).",
        })

    if calendar:
        ev = calendar[0]
        bullets.append({
            "tag": "Takvim",
            "text": f"Yaklaşan önemli veri: {ev['date'][:10]} • {ev['country']} — {ev['title']}" + (f" (Beklenti: {ev['forecast']})" if ev.get("forecast") else ""),
        })

    return {
        "mode": "rule_based",
        "model": None,
        "generated_at": now_tr().strftime("%Y-%m-%d %H:%M"),
        "headline": "Günün Piyasa Özeti (Otomatik Rakam Özeti)",
        "bullets": bullets[:5],
    }


def generate_gemini_summary(
    fx: dict[str, Any],
    markets: dict[str, Any],
    tefas: dict[str, Any],
    fng: dict[str, Any],
    news: list[dict[str, str]],
    calendar: list[dict[str, str]],
) -> dict[str, Any] | None:
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        print("[INFO] GEMINI_API_KEY tanimli degil; kural tabanli ozet kullanilacak.")
        return None

    context_lines = [
        f"Tarih (TSI): {now_tr().strftime('%Y-%m-%d %H:%M')}",
        f"TCMB Spot USD/TRY: {fx.get('usdTry')}, EUR/TRY: {fx.get('eurTry')} (Tarih: {fx.get('date')})",
        f"Kripto Korku & Acgozluluk Endeksi: {fng.get('value')}/100 ({fng.get('label')})",
    ]
    for cid in ("pax-gold", "bitcoin", "ethereum", "solana", "tether"):
        m = markets.get(cid)
        if m:
            context_lines.append(
                f"{m['symbol']}: {m['price']} TRY | 24s: %{m.get('1d')} | 7g: %{m.get('7d')} | 30g: %{m.get('30d')}"
            )
    if "GPN" in tefas:
        g = tefas["GPN"]
        context_lines.append(f"TEFAS GPN: {g['price']} TRY | tarih: {g['date']} | gunluk: %{g.get('daily_pct')}")

    context_lines.append("\nSON HABER BASLIKLARI:")
    for item in news[:18]:
        context_lines.append(f"- [{item['region'].upper()} / {item['source']}] {item['title']}")

    if calendar:
        context_lines.append("\nYAKLASAN YUKSEK ONEMLI EKONOMIK TAKVIM:")
        for ev in calendar[:8]:
            context_lines.append(f"- {ev['date']} | {ev['country']} | {ev['title']} (Beklenti: {ev.get('forecast') or '-'}, Onceki: {ev.get('previous') or '-'})")

    prompt = (
        "Sen deneyimli bir kuresel finans editorusun. Asagidaki GERCEK piyasa verilerini, haber basliklarini ve ekonomik takvimi kullanarak "
        "turkce yatirimci ozeti uret.\n"
        "KURALLAR:\n"
        "1. Kuresel piyasalar (ABD/Fed, enflasyon, jeopolitik, emtia, altin, kripto) oncelikli olsun; Turkiye ile ilgili onemli bir haber/veri varsa mutlaka bir maddeye ekle.\n"
        "2. Sadece verilen verilerden ve basliklardan yararlan; ASLA rakam, tarih veya gelisme uydurma.\n"
        "3. Yatirim tavsiyesi verme (al/sat deme), nesnel ve net bilgi dili kullan.\n"
        "4. Tam olarak su JSON formatinda yanit ver (baska hicbir metin ekleme):\n"
        '{"headline": "Kisa 1 cumlelik gunun manseti", "bullets": [{"tag": "Kuresel", "text": "..."}, {"tag": "Altin", "text": "..."}, {"tag": "Kripto", "text": "..."}, {"tag": "Turkiye", "text": "..."}, {"tag": "Takvim", "text": "..."}]}\n'
        "Toplam 4 veya 5 kisa, vurucu Turkce madde yaz. HTML etiketi kullanma.\n\n"
        + "\n".join(context_lines)
    )

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.25,
            "maxOutputTokens": 1200,
            "responseMimeType": "application/json",
        },
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=30)
            if resp.status_code == 429:
                print(f"[WARN] {model} kota siniri (429), yedek modele geciliyor.")
                continue
            resp.raise_for_status()
            payload = resp.json()
            candidates = payload.get("candidates") or []
            if not candidates:
                continue
            parts = candidates[0].get("content", {}).get("parts") or []
            raw_text = "".join(str(p.get("text") or "") for p in parts).strip()
            raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text).strip()
            parsed = json.loads(raw_text)
            headline = clean_text(str(parsed.get("headline") or ""), 140)
            bullets_raw = parsed.get("bullets") or []
            bullets: list[dict[str, str]] = []
            for b in bullets_raw[:6]:
                if isinstance(b, dict):
                    tag = clean_text(str(b.get("tag") or "Özet"), 20)
                    txt = clean_text(str(b.get("text") or ""), 280)
                    if txt:
                        bullets.append({"tag": tag, "text": txt})
            if headline and len(bullets) >= 3:
                return {
                    "mode": "gemini_ai",
                    "model": model,
                    "generated_at": now_tr().strftime("%Y-%m-%d %H:%M"),
                    "headline": headline,
                    "bullets": bullets[:5],
                }
        except Exception as exc:
            print(f"[WARN] Gemini {model} cagrisi basarisiz: {exc}")

    return None


# ---------------------------------------------------------------------------
# Ana Akis
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Portfoy Kokpiti Veri Ajani")
    parser.add_argument("--mode", choices=["full", "market", "tefas"], default="full")
    args = parser.parse_args()

    mode = args.mode
    print(f"[INFO] Veri ajani basladi. Mod: {mode} | Zaman: {now_tr().strftime('%Y-%m-%d %H:%M:%S TSI')}")

    tracked_funds = load_tracked_funds()
    prev_data = load_json_safe(DATA_PATH, {})
    if not isinstance(prev_data, dict):
        prev_data = {}

    history = load_json_safe(HISTORY_PATH, {"fx": {"usdTry": {}, "eurTry": {}}, "markets": {}, "funds": {}})
    if not isinstance(history, dict):
        history = {"fx": {"usdTry": {}, "eurTry": {}}, "markets": {}, "funds": {}}
    history.setdefault("fx", {"usdTry": {}, "eurTry": {}})
    history.setdefault("markets", {})
    history.setdefault("funds", {})

    sources = dict(prev_data.get("sources") or {})
    ts_str = now_tr().strftime("%Y-%m-%d %H:%M")
    today_str = now_tr().strftime("%Y-%m-%d")

    fx = dict(prev_data.get("fx") or {})
    markets = dict(prev_data.get("markets") or {})
    fng = dict(prev_data.get("fng") or {"value": 50, "label": "Nötr"})
    tefas_detailed = dict(prev_data.get("tefas") or {})
    all_funds = dict(prev_data.get("all_funds") or {})
    news = list(prev_data.get("news") or [])
    calendar = list(prev_data.get("calendar") or [])
    ai_summary = prev_data.get("ai_summary")

    core_ok = 0
    core_attempted = 0

    # --- TCMB FX, CoinGecko, FNG, Haber, Takvim ---
    if mode in ("full", "market"):
        core_attempted += 1
        try:
            fx_new = fetch_tcmb_fx()
            fx_new["usdtTry"] = fx.get("usdtTry")
            fx_new["stale"] = False
            fx = fx_new
            sources["tcmb"] = {"ok": True, "stale": False, "updated_at": ts_str}
            history["fx"].setdefault("usdTry", {})[fx["date"]] = fx["usdTry"]
            history["fx"].setdefault("eurTry", {})[fx["date"]] = fx["eurTry"]
            history["fx"]["usdTry"] = trim_history_series(history["fx"]["usdTry"])
            history["fx"]["eurTry"] = trim_history_series(history["fx"]["eurTry"])
            core_ok += 1
            print(f"[OK] TCMB FX: USD/TRY={fx['usdTry']} EUR/TRY={fx['eurTry']} ({fx['date']})")
        except Exception as exc:
            print(f"[ERROR] TCMB FX alinamadi: {exc}")
            if fx:
                fx["stale"] = True
            sources["tcmb"] = {"ok": False, "stale": True, "updated_at": ts_str, "error": str(exc)[:140]}

        core_attempted += 1
        try:
            markets_new, usdt_try = fetch_coingecko_markets()
            markets = markets_new
            if usdt_try:
                fx["usdtTry"] = usdt_try
            sources["coingecko"] = {"ok": True, "stale": False, "updated_at": ts_str}
            for cid, m in markets.items():
                history["markets"].setdefault(cid, {})[today_str] = m["price"]
                history["markets"][cid] = trim_history_series(history["markets"][cid])
            core_ok += 1
            print(f"[OK] CoinGecko: {len(markets)} varlik guncellendi.")
        except Exception as exc:
            print(f"[ERROR] CoinGecko alinamadi: {exc}")
            sources["coingecko"] = {"ok": False, "stale": True, "updated_at": ts_str, "error": str(exc)[:140]}

        try:
            fng = fetch_fng()
            sources["fng"] = {"ok": True, "stale": False, "updated_at": ts_str}
            print(f"[OK] FNG: {fng['value']} ({fng['label']})")
        except Exception as exc:
            print(f"[WARN] FNG alinamadi: {exc}")
            sources["fng"] = {"ok": False, "stale": True, "updated_at": ts_str, "error": str(exc)[:140]}

        news_new, rss_errors = fetch_news_feeds()
        if news_new:
            news = news_new
            sources["news"] = {"ok": len(rss_errors) == 0, "stale": False, "updated_at": ts_str, "count": len(news_new)}
            print(f"[OK] RSS: {len(news_new)} baslik toplandi (hata sayisi: {len(rss_errors)}).")
        else:
            sources["news"] = {"ok": False, "stale": True, "updated_at": ts_str, "error": "; ".join(rss_errors)[:160]}

        try:
            calendar = fetch_economic_calendar()
            sources["calendar"] = {"ok": True, "stale": False, "updated_at": ts_str, "count": len(calendar)}
            print(f"[OK] Takvim: {len(calendar)} onemli veri bulundu.")
        except Exception as exc:
            print(f"[WARN] Ekonomik takvim alinamadi: {exc}")
            sources["calendar"] = {"ok": False, "stale": True, "updated_at": ts_str, "error": str(exc)[:140]}

    # --- TEFAS ---
    if mode in ("full", "tefas"):
        core_attempted += 1
        try:
            tefas_new, all_funds_new, tefas_date = fetch_tefas_all(tracked_funds)
            tefas_detailed = tefas_new
            all_funds = all_funds_new
            for code, item in tefas_new.items():
                history["funds"].setdefault(code, {})[item["date"]] = item["price"]
                history["funds"][code] = trim_history_series(history["funds"][code])
            sources["tefas"] = {
                "ok": True,
                "stale": False,
                "updated_at": ts_str,
                "data_date": tefas_date,
                "fund_count": len(all_funds_new),
            }
            core_ok += 1
            print(f"[OK] TEFAS: {len(all_funds_new)} fon ve {len(tefas_new)} takip edilen fon ({tefas_date}) kaydedildi.")
        except Exception as exc:
            print(f"[ERROR] TEFAS alinamadi: {exc}")
            sources["tefas"] = {"ok": False, "stale": True, "updated_at": ts_str, "error": str(exc)[:160]}

    # --- AI Ozet ---
    if mode in ("full", "market") or not ai_summary:
        gemini_res = generate_gemini_summary(fx, markets, tefas_detailed, fng, news, calendar)
        if gemini_res:
            ai_summary = gemini_res
            sources["ai_summary"] = {"ok": True, "mode": "gemini_ai", "model": gemini_res["model"], "updated_at": ts_str}
            print(f"[OK] Gemini AI ozet uretildi ({gemini_res['model']}).")
        else:
            ai_summary = build_rule_based_summary(fx, markets, tefas_detailed, fng, calendar)
            sources["ai_summary"] = {"ok": True, "mode": "rule_based", "updated_at": ts_str}

    # --- Kisa tek satirlik ozet (geri uyumluluk ve hizli rozet icin) ---
    summary_headline = (ai_summary or {}).get("headline") or "Günün piyasa verileri güncellendi."

    output_data = {
        "schema_version": 2,
        "updated_at": ts_str,
        "fx": fx,
        "fng": fng,
        "markets": markets,
        "tefas": tefas_detailed,
        "all_funds": all_funds,
        "tracked_funds": tracked_funds,
        "news": news[:24],
        "calendar": calendar[:12],
        "ai_summary": ai_summary,
        "summary": summary_headline,
        "sources": sources,
    }

    history["updated_at"] = ts_str

    # Atomik yazim
    write_json_atomic(DATA_PATH, output_data, compact=False)
    write_json_atomic(HISTORY_PATH, history, compact=True)
    print(f"[INFO] data.json ve history.json atomik olarak kaydedildi ({core_ok}/{core_attempted} ana kaynak basarili).")

    # Kritik hata kontrolu: sessiz basariya izin verme!
    if mode == "tefas" and core_ok == 0:
        print("[FATAL] TEFAS modunda hicbir veri alinamadi.")
        sys.exit(1)
    if core_attempted > 0 and core_ok == 0:
        print("[FATAL] Tum ana veri kaynaklari basarisiz oldu.")
        sys.exit(1)


if __name__ == "__main__":
    main()
