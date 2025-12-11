import os
import time
from math import ceil
from datetime import datetime, timezone

import pandas as pd
import requests

BASE = "https://api.exchange.coinbase.com/products"

GRANULARITY = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "6h": 21600,
    "1d": 86400,
}

def _to_iso(t):
    if isinstance(t, datetime):
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return t.isoformat().replace("+00:00", "Z")
    dt = pd.to_datetime(t, utc=True)
    return dt.isoformat().replace("+00:00", "Z")

def _to_dt(t):
    if isinstance(t, datetime):
        if t.tzinfo is None:
            return t.replace(tzinfo=timezone.utc)
        return t.astimezone(timezone.utc)
    return pd.to_datetime(t, utc=True).to_pydatetime().replace(tzinfo=timezone.utc)

def _granularity_seconds(g):
    if isinstance(g, str):
        if g not in GRANULARITY:
            raise ValueError(f"granularity must be one of {list(GRANULARITY.keys())}")
        return GRANULARITY[g]
    if isinstance(g, int):
        if g not in GRANULARITY.values():
            raise ValueError(f"granularity seconds must be one of {list(GRANULARITY.values())}")
        return g
    raise ValueError("granularity must be str key or int seconds")

def _fetch(product_id, start_iso, end_iso, granularity_sec):
    params = {"start": start_iso, "end": end_iso, "granularity": granularity_sec}
    r = requests.get(f"{BASE}/{product_id}/candles", params=params, timeout=10)
    r.raise_for_status()
    return r.json()

def download_candles(product_id, granularity, start_time, end_time=None, out_path=None, pause=0.2):
    gran_sec = _granularity_seconds(granularity)
    start_dt = _to_dt(start_time)
    end_dt = _to_dt(end_time) if end_time else datetime.now(timezone.utc)

    if end_dt <= start_dt:
        raise ValueError("end_time must be after start_time")

    total_seconds = (end_dt - start_dt).total_seconds()
    max_span = 300 * gran_sec  # 300 candles per request
    steps_total = ceil(total_seconds / max_span)

    dfs = []
    cur_start = start_dt
    step_idx = 0
    header_written = False

    if out_path:
        dir_ = os.path.dirname(out_path)
        if dir_:
            os.makedirs(dir_, exist_ok=True)
        if os.path.exists(out_path):
            os.remove(out_path)

    while cur_start < end_dt:
        cur_end = cur_start + pd.Timedelta(seconds=max_span)
        if cur_end > end_dt:
            cur_end = end_dt

        step_idx += 1
        print(f"{product_id} {step_idx}/{steps_total}")

        s_iso = _to_iso(cur_start)
        e_iso = _to_iso(cur_end)

        page = _fetch(product_id, s_iso, e_iso, gran_sec)
        if page:
            df_page = pd.DataFrame(
                page,
                columns=["time", "low", "high", "open", "close", "volume"],
            )
            df_page["time"] = pd.to_datetime(df_page["time"], unit="s", utc=True)
            df_page = df_page.set_index("time").sort_index()

            for c in ["open", "high", "low", "close", "volume"]:
                df_page[c] = df_page[c].astype(float)

            dfs.append(df_page)

            if out_path:
                mode = "a"
                header = not header_written
                df_page.to_csv(out_path, mode=mode, header=header)
                header_written = True

        cur_start = cur_end
        time.sleep(pause)

    if not dfs:
        return pd.DataFrame()

    df = pd.concat(dfs).sort_index()
    return df