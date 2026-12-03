import os, json, sys
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import pandas as pd
import requests

SYMBOLS = ["XAUUSD=X", "GC=F"]      # पहला न चले तो दूसरा
LOOKBACK_MIN = 60                    # इतने मिनट के अंदर टूटा हुआ लेवल ही भेजो
SYD, TOK, IST = ZoneInfo("Australia/Sydney"), ZoneInfo("Asia/Tokyo"), ZoneInfo("Asia/Kolkata")
STATE_FILE = "state.json"


def in_asia(ts):
    syd, tok = ts.astimezone(SYD).time(), ts.astimezone(TOK).time()
    return (time(8, 0) <= syd < time(17, 0)) or (time(9, 0) <= tok < time(18, 0))


def find_breaks(df):
    """हर Asia सेशन के बाद का पहला High/Low ब्रेक ढूँढता है।"""
    events = []
    prev = None
    hi = lo = None
    locked = None
    valid = False
    start = None
    hi_done = lo_done = False
    for ts, row in df.iterrows():
        cur = in_asia(ts)
        if cur:
            if prev is None or not prev:
                valid = prev is not None      # डेटा बीच से शुरू हुआ तो बेकार
                hi, lo, start, locked = row["High"], row["Low"], ts, None
                hi_done = lo_done = False
            else:
                hi, lo = max(hi, row["High"]), min(lo, row["Low"])
        else:
            if prev and valid:
                locked = (hi, lo)
            if locked and valid:
                if not hi_done and row["High"] > locked[0]:
                    hi_done = True
                    events.append(("HIGH", ts, locked[0], start))
                if not lo_done and row["Low"] < locked[1]:
                    lo_done = True
                    events.append(("LOW", ts, locked[1], start))
        prev = cur
    return events


def get_data():
    import yfinance as yf
    for sym in SYMBOLS:
        try:
            df = yf.download(sym, period="7d", interval="5m", progress=False, auto_adjust=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df = df.dropna()
            if len(df) > 50:
                df.index = df.index.tz_convert("UTC") if df.index.tz else df.index.tz_localize("UTC")
                return sym, df
        except Exception as e:
            print("data error", sym, e)
    return None, None


def send(text):
    token, chat = os.environ["TG_TOKEN"], os.environ["TG_CHAT_ID"]
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": text}, timeout=20)
    print("telegram:", r.status_code, r.text[:200])


def main():
    if os.environ.get("TEST", "").lower() == "true":
        send("✅ टेस्ट: Gold Asia अलर्ट सेटअप सही चल रहा है।")
        return
    try:
        state = json.load(open(STATE_FILE))
    except Exception:
        state = {"sent": []}
    sym, df = get_data()
    if df is None:
        print("कोई डेटा नहीं मिला (मार्केट बंद हो सकता है)")
        return
    now = datetime.now(timezone.utc)
    last_price = float(df["Close"].iloc[-1])
    for side, ts, level, start in find_breaks(df):
        key = f"{side}-{start.isoformat()}"
        if key in state["sent"] or now - ts.to_pydatetime() > timedelta(minutes=LOOKBACK_MIN):
            continue
        word = "HIGH" if side == "HIGH" else "LOW"
        send(f"🔔 Gold ने Asian {word} तोड़ा\nलेवल: {level:.2f}\nअभी का भाव: {last_price:.2f}\n"
             f"टाइम (IST): {ts.astimezone(IST):%d %b %H:%M}\nडेटा: {sym}")
        state["sent"].append(key)
    state["sent"] = state["sent"][-30:]
    json.dump(state, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
