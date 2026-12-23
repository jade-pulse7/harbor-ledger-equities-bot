#!/usr/bin/env python3
"""Live US equities paper-trading bot for predicted.gg.

Long-only momentum rotation over 15 liquid US stocks/ETFs.
Prices come from TradingView's scanner endpoint (one batched POST per cycle).
Orders go to the predicted.gg paper API, tagged mf1.<commit8>.<seq>.
Stdlib only.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

DEFAULT_API_URL = "https://api.predicted.gg"
SCANNER_URL = "https://scanner.tradingview.com/america/scan"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

UNIVERSE = [
    ("AMEX:SPY", "SPY"),
    ("NASDAQ:QQQ", "QQQ"),
    ("NASDAQ:NVDA", "NVDA"),
    ("NASDAQ:AAPL", "AAPL"),
    ("NASDAQ:MSFT", "MSFT"),
    ("NASDAQ:AMZN", "AMZN"),
    ("NASDAQ:GOOGL", "GOOGL"),
    ("NASDAQ:META", "META"),
    ("NASDAQ:TSLA", "TSLA"),
    ("NASDAQ:AVGO", "AVGO"),
    ("NYSE:JPM", "JPM"),
    ("NASDAQ:COST", "COST"),
    ("NYSE:UNH", "UNH"),
    ("NYSE:XOM", "XOM"),
    ("NYSE:LLY", "LLY"),
]

TARGET_WEIGHT = 0.06
MAX_NAMES = 4
MIN_TRADE_FRAC = 0.007
MAX_INVESTED_FRAC = 0.30
RSI_MIN = 40.0
RSI_MAX = 78.0
SESSION_START_MIN = 14 * 60 + 30  # 14:30 UTC
SESSION_END_MIN = 21 * 60  # 21:00 UTC

_seq_last = 0


class MarketClosed(Exception):
    """Raised when the venue reports the session is closed."""


def log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{ts}] {msg}", flush=True)


def is_regular_session(now_utc) -> bool:
    """True only inside the US regular session window: Mon-Fri 14:30-21:00 UTC."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    now_utc = now_utc.astimezone(timezone.utc)
    if now_utc.weekday() >= 5:
        return False
    minutes = now_utc.hour * 60 + now_utc.minute
    return SESSION_START_MIN <= minutes < SESSION_END_MIN


def next_seq() -> int:
    global _seq_last
    seq = int(time.time())
    if seq <= _seq_last:
        seq = _seq_last + 1
    _seq_last = seq
    return seq


def http_json(method: str, url: str, api_key: str = None, body=None, timeout: int = 30):
    """Perform an HTTP request and return parsed JSON (or raw text on non-JSON).

    Returns (ok, status, data). On HTTPError 422 mentioning session_closed or
    market closed, raises MarketClosed. Other HTTP errors are printed and
    returned as (False, status, text).
    """
    data = None
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            status = resp.status
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            raw = exc.read().decode("utf-8", errors="replace")
        except Exception:
            raw = ""
        low = raw.lower()
        if status == 422 and ("session_closed" in low or "market closed" in low):
            raise MarketClosed(raw[:200])
        log(f"HTTP {status} {method} {url}: {raw[:200]}")
        return False, status, raw
    except Exception as exc:  # network errors, timeouts
        log(f"ERR {method} {url}: {exc}")
        return False, 0, str(exc)

    if not raw.strip():
        return True, status, {}
    try:
        return True, status, json.loads(raw)
    except json.JSONDecodeError:
        return True, status, raw


def fetch_prices(tv_tickers):
    """One batched scanner POST. Returns {tv_ticker: {close, perf_w, perf_m, sma50, rsi}}."""
    body = {
        "symbols": {"tickers": list(tv_tickers), "query": {"types": []}},
        "columns": ["close", "Perf.W", "Perf.1M", "SMA50", "RSI"],
    }
    ok, _status, payload = http_json("POST", SCANNER_URL, body=body)
    out = {}
    if not ok or not isinstance(payload, dict):
        return out
    for row in payload.get("data") or []:
        sym = row.get("s")
        vals = row.get("d") or []
        if not sym or len(vals) < 5:
            continue
        close, perf_w, perf_m, sma50, rsi = vals[:5]
        if None in (close, perf_w, perf_m, sma50, rsi):
            continue
        out[sym] = {
            "close": float(close),
            "perf_w": float(perf_w),
            "perf_m": float(perf_m),
            "sma50": float(sma50),
            "rsi": float(rsi),
        }
    return out


def fetch_account(api_url, api_key):
    ok, _status, payload = http_json("GET", f"{api_url}/v1/account", api_key=api_key)
    if not ok or not isinstance(payload, dict):
        return None
    acct = payload
    if "equity" not in acct and "cash" not in acct and isinstance(payload.get("account"), dict):
        acct = payload["account"]
    val = acct.get("equity")
    if val is None:
        val = acct.get("cash")
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def fetch_positions(api_url, api_key):
    """Returns {symbol: {"qty": float, "mark_price": float|None}}."""
    ok, _status, payload = http_json("GET", f"{api_url}/v1/positions", api_key=api_key)
    out = {}
    if not ok:
        return out
    items = None
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("items", "positions", "data"):
            if isinstance(payload.get(key), list):
                items = payload[key]
                break
    if not items:
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        sym = item.get("symbol")
        if not sym:
            continue
        try:
            qty = float(item.get("qty") or 0.0)
        except (TypeError, ValueError):
            qty = 0.0
        mp = item.get("mark_price")
        try:
            mp = float(mp) if mp is not None else None
        except (TypeError, ValueError):
            mp = None
        if mp is not None and mp <= 0:
            mp = None
        prev = out.get(sym)
        if prev:
            prev["qty"] += qty
            if prev["mark_price"] is None and mp is not None:
                prev["mark_price"] = mp
        else:
            out[sym] = {"qty": qty, "mark_price": mp}
    return out


def submit_order(api_url, api_key, commit8, symbol, side, notional=None, qty=None):
    """Single place where every order is built and given a client_order_id."""
    body = {
        "client_order_id": f"mf1.{commit8}.{next_seq()}",
        "symbol": symbol,
        "asset_class": "stock",
        "side": side,
        "type": "market",
    }
    if side == "buy":
        body["notional"] = f"{notional:.2f}"
    else:
        body["qty"] = f"{qty:.6f}"
    body["time_in_force"] = "day"
    ok, status, payload = http_json("POST", f"{api_url}/v1/orders", api_key=api_key, body=body)
    if ok:
        log(f"ORDER {side} {symbol} id={body['client_order_id']} "
            f"{'notional=' + body['notional'] if side == 'buy' else 'qty=' + body['qty']} status={status}")
    else:
        log(f"ORDER FAILED {side} {symbol} status={status}")
    return ok


def run_cycle(cfg):
    api_url = cfg["api_url"]
    api_key = cfg["api_key"]
    commit8 = cfg["commit8"]

    now_utc = datetime.now(timezone.utc)
    if not is_regular_session(now_utc):
        log(f"outside US regular session ({now_utc.strftime('%a %H:%M UTC')}), skipping cycle")
        return

    equity = fetch_account(api_url, api_key)
    if equity is None or equity <= 0:
        log("no equity available, skipping cycle")
        return
    positions = fetch_positions(api_url, api_key)
    prices = fetch_prices(cfg["tv_tickers"])

    # Momentum signal
    candidates = []
    for tv, sym in cfg["universe"]:
        p = prices.get(tv)
        if not p:
            continue
        if p["close"] > p["sma50"] and RSI_MIN <= p["rsi"] <= RSI_MAX:
            score = 0.6 * p["perf_w"] + 0.4 * p["perf_m"]
            if score > 0:
                candidates.append((score, sym))
    candidates.sort(key=lambda x: x[0], reverse=True)
    targets = [sym for _score, sym in candidates[:MAX_NAMES]]

    target_value = equity * TARGET_WEIGHT
    min_delta = equity * MIN_TRADE_FRAC

    def price_for(sym):
        if sym in positions and positions[sym]["mark_price"] is not None:
            return positions[sym]["mark_price"]
        for tv, s in cfg["universe"]:
            if s == sym and tv in prices:
                return prices[tv]["close"]
        return None

    symbols = list(dict.fromkeys(list(targets) + list(positions.keys())))
    log(f"cycle equity={equity:.2f} targets={','.join(targets) or '-'} "
        f"positions={','.join(positions.keys()) or '-'}")

    invested = 0.0
    for held_sym, held_pos in positions.items():
        held_px = price_for(held_sym)
        if held_px is not None and held_pos["qty"] > 0:
            invested += held_pos["qty"] * held_px
    max_invested = equity * MAX_INVESTED_FRAC

    for sym in symbols:
        pos = positions.get(sym, {"qty": 0.0, "mark_price": None})
        qty_held = pos["qty"]
        price = price_for(sym)
        if price is None and qty_held > 0:
            log(f"skip {sym}: no price")
            continue
        current_value = qty_held * price if price is not None else 0.0
        is_target = sym in targets
        tgt_value = target_value if is_target else 0.0
        delta = tgt_value - current_value
        if abs(delta) < min_delta:
            continue
        if delta > 0:
            if price is None:
                log(f"skip buy {sym}: no price")
                continue
            if invested + delta > max_invested:
                log(f"skip buy {sym}: notional {delta:.2f} would push invested "
                    f"{invested + delta:.2f} above cap {max_invested:.2f} "
                    f"({MAX_INVESTED_FRAC:.0%} of equity)")
                continue
            if submit_order(api_url, api_key, commit8, sym, "buy", notional=delta):
                invested += delta
        else:
            if price is None or price <= 0:
                log(f"skip sell {sym}: no price")
                continue
            sell_qty = min(qty_held, abs(delta) / price)
            if sell_qty < 0.000001:
                continue
            submit_order(api_url, api_key, commit8, sym, "sell", qty=sell_qty)


def load_config():
    api_key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip()
    if not api_key:
        print("error: CT_API_KEY is required", file=sys.stderr)
        return None
    if not re.fullmatch(r"[0-9a-f]{8}", commit8):
        print("error: RACE_COMMIT8 must be 8 lowercase hex chars", file=sys.stderr)
        return None

    api_url = os.environ.get("PREDICTED_API_URL", DEFAULT_API_URL).strip().rstrip("/") or DEFAULT_API_URL
    universe = list(UNIVERSE)
    raw = os.environ.get("TRADE_SYMBOLS", "").strip()
    if raw:
        wanted = {s.strip().upper() for s in raw.split(",") if s.strip()}
        universe = [(tv, s) for tv, s in universe if s.upper() in wanted]
        if not universe:
            print("error: TRADE_SYMBOLS matched no known symbols", file=sys.stderr)
            return None

    try:
        poll = float(os.environ.get("POLL_INTERVAL_SEC", "300"))
    except ValueError:
        poll = 300.0
    once = os.environ.get("ONCE", "").strip() == "1"

    return {
        "api_key": api_key,
        "commit8": commit8,
        "api_url": api_url,
        "universe": universe,
        "tv_tickers": [tv for tv, _s in universe],
        "poll": max(5.0, poll),
        "once": once,
    }


def main():
    cfg = load_config()
    if cfg is None:
        return 1
    log(f"starting bot symbols={len(cfg['universe'])} poll={cfg['poll']}s once={int(cfg['once'])}")
    while True:
        try:
            run_cycle(cfg)
        except MarketClosed as exc:
            log(f"market closed / session_closed, exiting: {str(exc)[:120]}")
            return 0
        except Exception as exc:
            log(f"cycle error: {exc}")
        if cfg["once"]:
            return 0
        try:
            time.sleep(cfg["poll"])
        except KeyboardInterrupt:
            log("interrupted, exiting")
            return 0


if __name__ == "__main__":
    sys.exit(main())
