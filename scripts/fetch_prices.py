"""Fetch daily close-price history for a ticker.

Runs on GitHub Actions (which has normal internet access) rather than in the
Claude sandbox, which blocks egress to arbitrary hosts. Tries Yahoo Finance's
public chart endpoint first, falls back to stooq.com. (Stooq used to be first;
by December 2026 it timed out for every ticker, about 40s each, stretching a
run to 20 minutes.)

Caches the merged history to data/prices/<TICKER>.csv so re-runs are cheap
and so a transient fetch failure can fall back to the last known-good data
instead of crashing the whole pipeline.
"""
import csv
import datetime as dt
import io
import json
import sys
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from common import PRICES_DIR

NY = ZoneInfo("America/New_York")

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; moomooinvest-dca-bot/1.0)"}


class FetchError(Exception):
    pass


# Sources that could not be reached in this run. Asking again for each of the
# remaining tickers would only wait out the same timeout.
_unreachable: set[str] = set()


def _fetch_stooq(ticker: str) -> list[tuple[dt.date, float]]:
    url = f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&i=d"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8")
    if "No data" in raw or not raw.strip():
        raise FetchError(f"stooq: no data for {ticker}")
    reader = csv.DictReader(io.StringIO(raw))
    out = []
    for row in reader:
        try:
            d = dt.datetime.strptime(row["Date"], "%Y-%m-%d").date()
            c = float(row["Close"])
        except (KeyError, ValueError):
            continue
        out.append((d, c))
    if not out:
        raise FetchError(f"stooq: parsed 0 rows for {ticker}")
    return sorted(out)


def _fetch_yahoo(ticker: str) -> list[tuple[dt.date, float]]:
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{ticker}?range=2y&interval=1d"
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.load(resp)
    result = payload["chart"]["result"][0]
    timestamps = result["timestamp"]
    closes = result["indicators"]["quote"][0]["close"]
    out = []
    for ts, c in zip(timestamps, closes):
        if c is None:
            continue
        d = dt.datetime.utcfromtimestamp(ts).date()
        out.append((d, float(c)))
    if not out:
        raise FetchError(f"yahoo: parsed 0 rows for {ticker}")
    return sorted(out)


def get_daily_lows(ticker: str) -> dict[str, float]:
    """{"YYYY-MM-DD": low} for the last few months of sessions.

    What decides whether a standing limit order filled: the low of every
    session since it was placed, not the close and not one snapshot. Yahoo
    only -- stooq back-adjusts its history for dividends, which would make a
    past low read lower than the price that actually traded.
    """
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{ticker}?range=6mo&interval=1d"
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.load(resp)
    result = payload["chart"]["result"][0]
    lows = result["indicators"]["quote"][0]["low"]
    return {
        dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).astimezone(NY).date().isoformat(): round(float(low), 4)
        for ts, low in zip(result["timestamp"], lows)
        if low is not None
    }


def get_extended_lows(ticker: str) -> dict[str, float]:
    """{"YYYY-MM-DD": low} of pre-market and after-hours trading.

    The user's orders fill there too: TSM 316.94 filled on 2026-12-15 after
    hours, while the regular session only got to 317.30. Uses the lowest
    15-minute CLOSE, not the bars' lows: thin trading prints stray lows (that
    same week showed TSM at 298.11 and, on a 337 day, 316.26).
    """
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{ticker}?range=60d&interval=15m&includePrePost=true"
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.load(resp)
    result = payload["chart"]["result"][0]
    out: dict[str, float] = {}
    for ts, close in zip(result["timestamp"], result["indicators"]["quote"][0]["close"]):
        at = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).astimezone(NY)
        if close is None or dt.time(9, 30) <= at.time() < dt.time(16, 0):
            continue
        day = at.date().isoformat()
        out[day] = min(out.get(day, float("inf")), round(float(close), 4))
    return out


def get_intraday_quote(ticker: str) -> tuple[dt.datetime, float, float | None]:
    """Return (utc_timestamp, price, session_low) for the most recent intraday tick.

    session_low is the lowest 1-minute low of the session so far, so a dip
    that recovered before the snapshot ran is still seen (a GTC limit order
    at that level would have filled on it).

    Distinct from get_history: this is a live snapshot for display only, not
    used for MA/ladder math (which stays keyed off the daily close). Raises
    FetchError if no live quote is available (e.g. market closed).
    """
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{ticker}?range=1d&interval=1m"
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.load(resp)
    result = payload["chart"]["result"][0]
    timestamps = result["timestamp"]
    quote = result["indicators"]["quote"][0]
    closes = quote["close"]
    # Prefer the exchange's official day low (same field /api/quote reads);
    # the minimum of 1-minute bar lows can include stray prints.
    session_low = result.get("meta", {}).get("regularMarketDayLow")
    if not isinstance(session_low, (int, float)):
        lows = [v for v in (quote.get("low") or []) if v is not None]
        session_low = min(lows) if lows else None
    session_low = float(session_low) if session_low is not None else None
    for ts, c in reversed(list(zip(timestamps, closes))):
        if c is not None:
            low = min(session_low, float(c)) if session_low is not None else float(c)
            return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc), float(c), low
    raise FetchError(f"yahoo intraday: no ticks for {ticker}")


def _cache_path(ticker: str):
    return PRICES_DIR / f"{ticker}.csv"


def _load_cache(ticker: str) -> list[tuple[dt.date, float]]:
    path = _cache_path(ticker)
    if not path.exists():
        return []
    out = []
    with open(path, "r") as f:
        reader = csv.reader(f)
        next(reader, None)
        for row in reader:
            if len(row) != 2:
                continue
            out.append((dt.date.fromisoformat(row[0]), float(row[1])))
    return sorted(out)


def _save_cache(ticker: str, history: list[tuple[dt.date, float]]) -> None:
    PRICES_DIR.mkdir(parents=True, exist_ok=True)
    with open(_cache_path(ticker), "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "close"])
        for d, c in history:
            writer.writerow([d.isoformat(), c])


def last_expected_session(now_et: dt.datetime) -> dt.date:
    """The most recent US trading day that should have a published close.

    Before 16:00 ET today's session isn't finished, so the answer is the
    previous weekday. Market holidays aren't tracked: on one this names a day
    no source will ever have, which costs an extra fetch from the second
    source and nothing else, since the result is merged either way.
    """
    day = now_et.date()
    if now_et.time() < dt.time(16, 0):
        day -= dt.timedelta(days=1)
    while day.weekday() >= 5:  # Sat/Sun -> back to Friday
        day -= dt.timedelta(days=1)
    return day


def get_history(ticker: str) -> tuple[list[tuple[dt.date, float]], str | None]:
    """Return (history, error). history is sorted ascending by date.

    Sources are tried in order and their rows are MERGED, with a later
    source's value winning for a date both cover, rather than the first
    non-throwing source being taken whole. Two reasons:

    1. A source can succeed and still be behind: on 2026-09-21 stooq (then
       asked first) returned a perfectly valid series that simply stopped at
       the 18th -- no exception, so Yahoo (which had the 21st) was never
       consulted and the dashboard sat on Friday's close through Monday
       night. Each source is now checked against
       last_expected_session and the next one is tried if it's behind.
    2. Overwriting the cache with one source's window silently discards
       history that source happens not to cover, which matters because MA250
       needs 250 sessions. Merging into the cached rows keeps the longest
       series anyone has seen.

    Falls back to the cached copy alone (and reports the error) if every live
    source fails, so a bad network day degrades to "stale data" rather than
    a crash.
    """
    errors = []
    merged = dict(_load_cache(ticker))
    cutoff = last_expected_session(dt.datetime.now(dt.timezone.utc).astimezone(NY))
    fetched_any = False

    for fetcher, name in ((_fetch_yahoo, "yahoo"), (_fetch_stooq, "stooq")):
        if name in _unreachable:
            errors.append(f"{name}: unreachable earlier in this run")
            continue
        try:
            rows = fetcher(ticker)
        except OSError as exc:  # timeouts, connection errors, HTTP errors
            errors.append(f"{name}: {exc}")
            if not isinstance(exc, urllib.error.HTTPError):
                _unreachable.add(name)
            continue
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
            continue
        fetched_any = True
        merged.update(rows)
        if rows[-1][0] >= cutoff:
            break  # already current -- no need to ask the next source

    if not merged:
        return [], "live fetch failed (" + "; ".join(errors) + ") and no cached data available"

    history = sorted(merged.items())
    if history[-1][0] < cutoff:
        # Not an error (a holiday looks the same), but say so: a source that
        # fails or lags is otherwise invisible while another one succeeds.
        print(f"[{ticker}] latest close {history[-1][0]}, expected {cutoff}; {'; '.join(errors) or 'no source had it'}",
              file=sys.stderr)
    if not fetched_any:
        return history, "live fetch failed (" + "; ".join(errors) + "), using cached data"
    _save_cache(ticker, history)
    return history, None
