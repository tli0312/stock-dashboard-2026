"""
update_data.py
==============
Fetches fresh YTD stock data from Yahoo Finance and regenerates stock_dashboard.html.

Usage:
    pip install yfinance
    python update_data.py

Run this anytime to refresh the dashboard with the latest prices.
GitHub Actions runs this automatically on weekdays at market close.
"""

import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

try:
    import yfinance as yf
except ImportError:
    print("Missing dependency. Run: pip install yfinance")
    sys.exit(1)

# ── Stock definitions ──────────────────────────────────────────────────────
STOCKS_META = [
    {"ticker": "CRCL", "name": "Circle Internet Group", "start": 79.30,   "sector": "Fintech",        "reason": "Peaked +68% in March; rival stablecoin plans, slowing USDC growth and a Nov–Dec crypto selloff drove it to −45%"},
    {"ticker": "MU",   "name": "Micron Technology",     "start": 285.41,  "sector": "Semiconductors", "reason": "YTD leader: HBM shortage and a $50B quarterly sales guide drove a June peak of +325%; Nov AI-chip rout cut it to +159%"},
    {"ticker": "ASML", "name": "ASML Holding NV",       "start": 1069.86, "sector": "Semiconductors", "reason": "AI chip demand and two 2026 guidance raises lifted it +85% by June; Q4 chip-stock rout trimmed it to +19%"},
    {"ticker": "RTX",  "name": "RTX Corp",              "start": 183.40,  "sector": "Defense",        "reason": "Iran war missile demand, a $340B backlog and twice-raised guidance; peaked +22% in Aug, now +12%"},
    {"ticker": "GLDM", "name": "SPDR Gold MiniShares",  "start": 85.37,   "sector": "Commodity ETF",  "reason": "Gold hit a Jan record near $5,600 (+25%), then sank as a hawkish Fed, rising rates and a strong dollar took hold; −15%"},
    {"ticker": "RKLB", "name": "Rocket Lab",            "start": 69.76,   "sector": "Aerospace",      "reason": "SpaceX IPO buzz drove a May run to +115%; Neutron's first launch slipping to 2027 and the Nov selloff left it −18%"},
    {"ticker": "COPX", "name": "Global X Copper Miners","start": 71.79,   "sector": "Mining ETF",     "reason": "Copper's record run lifted it +34% by late Aug; AI-trade unwind and weak China demand sent copper into a bear market, −18%"},
    {"ticker": "AMD",  "name": "Advanced Micro Devices","start": 214.16,  "sector": "Semiconductors", "reason": "Meta 6 GW GPU deal powered an Oct 6 high of +203%; OpenAI demand doubts and the Nov AI selloff cut it to +91%"},
    {"ticker": "NVDA", "name": "NVIDIA Corp",           "start": 186.50,  "sector": "Semiconductors", "reason": "Hit +28% on Oct 6, then CEO Huang's Nov resignation scandal, a reported SEC probe and a delayed 10-Q sent it to −34%"},
    {"ticker": "VKTX", "name": "Viking Therapeutics",   "start": 35.18,   "sector": "Biotech",        "reason": "Obesity-drug swings: Sep trial pop faded to an Oct low of −31%; unconfirmed AbbVie buyout chatter lifted it to +13% in Dec"},
    {"ticker": "AVGO", "name": "Broadcom Inc",          "start": 346.10,  "sector": "Semiconductors", "reason": "Custom AI-chip boom lifted it +39% by June; worries over its OpenAI/Anthropic financing guarantees erased it, now +1%"},
    {"ticker": "PLTR", "name": "Palantir Technologies", "start": 177.75,  "sector": "AI/Data",        "reason": "Valuation fears sank it −40% by June; blowout Q2 sparked a 50% August rally; Nov AI selloff left it flat (−1%)"},
    {"ticker": "TSLA", "name": "Tesla Inc",             "start": 449.72,  "sector": "EV/Auto",        "reason": "Q2 profit miss and falling deliveries sank it to −34% in July; SpaceX merger talks collapsed in Dec; −19%"},
]
BENCHMARK_META = {"ticker": "VOO", "name": "Vanguard S&P 500", "start": 627.13, "sector": "ETF"}


YEAR_START = "2025-12-31"   # anchor day (Dec 31 close = 0% YTD)
YEAR_END   = date(2026, 12, 31)
SNAPSHOT   = Path(__file__).parent / "data_snapshot.json"


def fetch_ytd(ticker, dec31_price, retries=3):
    """Download 2026 daily closes from Yahoo Finance.

    The first point is always the Dec 31 anchor price, followed by one point
    per trading day *after* Dec 31, so dates / prices / ytd_pct line up 1:1.
    """
    print(f"  Fetching {ticker}...", end=" ", flush=True)
    end = min(date.today(), YEAR_END) + timedelta(days=1)
    for attempt in range(1, retries + 1):
        try:
            hist = yf.Ticker(ticker).history(start=YEAR_START, end=str(end))
            closes = hist["Close"].dropna() if not hist.empty else []
            rows = [(str(d.date()), round(float(c), 2))
                    for d, c in zip(getattr(closes, "index", []), closes)
                    if str(d.date()) > YEAR_START]
            if not rows:
                raise ValueError("no data returned")
            dates   = [YEAR_START]  + [d for d, _ in rows]
            prices  = [dec31_price] + [p for _, p in rows]
            ytd_pct = [round((p / dec31_price - 1) * 100, 2) for p in prices]
            print(f"✅  {len(dates)} days  last=${prices[-1]:.2f} ({ytd_pct[-1]:+.2f}%)")
            return {"dates": dates, "prices": prices, "ytd_pct": ytd_pct,
                    "end": prices[-1], "ytd": ytd_pct[-1]}
        except Exception as e:
            if attempt < retries:
                time.sleep(5 * attempt)
            else:
                print(f"❌ {e}")
    return None


def load_previous():
    """Last good data, keyed by ticker, so one failed download never wipes history."""
    try:
        snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        return {s["ticker"]: s for s in snap["stocks"] + [snap["benchmark"]]}
    except Exception:
        return {}


def build_data():
    print(f"\n📈  Fetching YTD data  ({date.today()})\n")
    previous = load_previous()
    live_count = 0

    def entry_for(meta):
        nonlocal live_count
        live = fetch_ytd(meta["ticker"], meta["start"])
        if live:
            live_count += 1
            return {**meta, **live}
        old = previous.get(meta["ticker"])
        if old:
            print(f"     ↳ keeping previous data for {meta['ticker']} (through {old['dates'][-1]})")
            keep = {k: old[k] for k in ("dates", "prices", "ytd_pct", "end", "ytd")}
            return {**meta, **keep}
        return None

    stocks_out = [e for e in (entry_for(m) for m in STOCKS_META) if e]
    benchmark_out = entry_for(BENCHMARK_META)

    if live_count == 0:
        print("\n❌  Could not download any prices from Yahoo Finance; leaving the dashboard unchanged.")
        sys.exit(1)
    if not stocks_out or not benchmark_out:
        print("\n❌  Missing data and no previous snapshot to fall back on.")
        sys.exit(1)

    stocks_out.sort(key=lambda s: s["ytd"], reverse=True)
    for i, s in enumerate(stocks_out):
        s["rank"] = i + 1

    as_of = max(s["dates"][-1] for s in stocks_out + [benchmark_out])
    return {"stocks": stocks_out, "benchmark": benchmark_out,
            "as_of": as_of, "data_source": "live"}


def inject_into_html(data):
    """Replace the embedded data variables inside stock_dashboard.html."""
    html_path = Path(__file__).parent / "stock_dashboard.html"
    if not html_path.exists():
        print(f"❌  {html_path} not found")
        return False

    html = html_path.read_text(encoding="utf-8")
    stocks_js = json.dumps(data["stocks"])
    bench_js  = json.dumps(data["benchmark"])
    as_of     = data["as_of"]

    # The dashboard uses shortened variable names ES (stocks) and EB (benchmark)
    # Pattern matches:  const ES = [...];
    new_html = re.sub(
        r'(const ES\s*=\s*)\[.*?\](;)',
        lambda m: m.group(1) + stocks_js + m.group(2),
        html, flags=re.DOTALL
    )
    new_html = re.sub(
        r'(const EB\s*=\s*)\{.*?\}(;)',
        lambda m: m.group(1) + bench_js + m.group(2),
        new_html, flags=re.DOTALL
    )
    # Update footer date (As of <span id="fdate">YYYY-MM-DD</span>)
    new_html = re.sub(
        r'(As of <span id="fdate">)\d{4}-\d{2}-\d{2}(</span>)',
        rf'\g<1>{as_of}\g<2>',
        new_html
    )
    new_html = re.sub(
        r'(last updated )\d{4}-\d{2}-\d{2}',
        rf'\g<1>{as_of}',
        new_html
    )

    if new_html == html:
        print("⚠️   No substitutions made — variable names may have changed in the HTML.")
    else:
        html_path.write_text(new_html, encoding="utf-8")
        print(f"\n✅  stock_dashboard.html updated  (as of {as_of})")

    return True


if __name__ == "__main__":
    data = build_data()
    inject_into_html(data)

    SNAPSHOT.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"📄  Snapshot saved → data_snapshot.json")
