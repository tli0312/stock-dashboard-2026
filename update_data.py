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
    {"ticker": "CRCL", "name": "Circle Internet Group", "start": 79.30,   "sector": "Fintech",        "reason": "Volatile first half: Feb peak +67% faded to a mid-year dip of −36%; recovered to +30% on renewed stablecoin momentum"},
    {"ticker": "MU",   "name": "Micron Technology",     "start": 285.41,  "sector": "Semiconductors", "reason": "YTD leader: HBM / AI memory supercycle, price rose 3.4x, peaked +325% in July before a ~21% pullback"},
    {"ticker": "ASML", "name": "ASML Holding NV",       "start": 1069.86, "sector": "Semiconductors", "reason": "Steady AI-capex climb with a May peak at +86%; eased to +54% after the July high"},
    {"ticker": "RTX",  "name": "RTX Corp",              "start": 183.40,  "sector": "Defense",        "reason": "Defense backlog supports a gradual grind higher, +22% by May, held above +10% since"},
    {"ticker": "GLDM", "name": "SPDR Gold MiniShares",  "start": 85.37,   "sector": "Commodity ETF",  "reason": "Gold hit a mid-year record (+25%) then gave back most gains; now only +4% YTD"},
    {"ticker": "RKLB", "name": "Rocket Lab",            "start": 69.76,   "sector": "Aerospace",      "reason": "Parabolic spring run to +115% collapsed; faded from +140% to below year start"},
    {"ticker": "COPX", "name": "Global X Copper Miners","start": 71.79,   "sector": "Mining ETF",     "reason": "Jan–Feb copper rout (−13%) fully reversed on grid/AI demand, now +27% YTD"},
    {"ticker": "AMD",  "name": "Advanced Micro Devices","start": 214.16,  "sector": "Semiconductors", "reason": "AI datacenter momentum drove a May high of +171%; profit-taking cut it to +113%"},
    {"ticker": "NVDA", "name": "NVIDIA Corp",           "start": 186.50,  "sector": "Semiconductors", "reason": "Quietly outperformed: Feb dip −12% recovered into a late-July ATH, +22% YTD"},
    {"ticker": "VKTX", "name": "Viking Therapeutics",   "start": 35.18,   "sector": "Biotech",        "reason": "Trial-driven rollercoaster: −22% in February, +15% in March, now back near year start"},
    {"ticker": "AVGO", "name": "Broadcom Inc",          "start": 346.10,  "sector": "Semiconductors", "reason": "Wildly volatile AI trade: +39% by April, −16% by May, settled +3% above start"},
    {"ticker": "PLTR", "name": "Palantir Technologies", "start": 177.75,  "sector": "AI/Data",        "reason": "Deep March selloff to −40% mostly recovered; +3% YTD but far below its spring highs"},
    {"ticker": "TSLA", "name": "Tesla Inc",             "start": 449.72,  "sector": "EV/Auto",        "reason": "Weak year: early Q1 slide to −23%, partial recovery, still 16% below year start"},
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
