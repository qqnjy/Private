# -*- coding: utf-8 -*-
"""Record the Threads side accounts' view counts by hand.

Threads only shows 瀏覽 in each account's own Insights, which needs a login as
that account, so the daily scrape cannot reach it — the follower count is all
the public profile gives. This writes whatever you read off Insights into
data/alt_views.json, which the 小號 page reads.

    python set_alt_views.py 海豹影片=28萬 好康分享=6.2萬 職場=2.1萬
    python set_alt_views.py --date 2026-12-17 海豹影片=20萬
    python set_alt_views.py --list

Accepts 萬/K notation and commas, so you can type what Insights shows.
The account can be named by its short name (海豹影片), its full target name
(小號_海豹影片) or its handle (sa_sn_no).
"""
import argparse
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "data", "alt_views.json")
ALT_TAG = "小號"


def taipei_today() -> str:
    return (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d")


def parse_count(raw: str) -> int:
    """'28萬' -> 280000, '9.8萬' -> 98000, '4,540' -> 4540."""
    s = raw.strip().replace(",", "").replace(" ", "")
    m = re.fullmatch(r"([\d.]+)\s*([萬万KkMm]?)", s)
    if not m:
        raise ValueError(f"看不懂的數字：{raw}")
    n, unit = float(m.group(1)), m.group(2).lower()
    mult = {"": 1, "萬": 10000, "万": 10000, "k": 1000, "m": 1000000}[unit]
    return int(round(n * mult))


def load() -> dict:
    if not os.path.exists(STORE):
        return {}
    with io.open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(data: dict) -> None:
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with io.open(STORE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)


def alt_targets() -> list:
    from models import supabase
    return [t for t in supabase.table("targets").select("*").execute().data
            if ALT_TAG in (t.get("tags") or "")]


def resolve(name: str, targets: list) -> str:
    """Short name, full target name or handle -> handle."""
    want = name.strip().lstrip("@")
    for t in targets:
        handle = (t["url"] or "").rstrip("/").split("@")[-1]
        short = (t["name"] or "").replace("小號_", "")
        if want in (handle, t["name"], short):
            return handle
    known = ", ".join((t["name"] or "").replace("小號_", "") for t in targets)
    raise SystemExit(f"找不到帳號「{name}」。目前有：{known}")


def main() -> None:
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("entries", nargs="*", help="帳號=瀏覽數，例如 海豹影片=28萬")
    ap.add_argument("--date", default=None, help="讀數日期，預設今天（台北）")
    ap.add_argument("--list", action="store_true", help="列出已記錄的內容")
    ap.add_argument("--dry", action="store_true", help="只顯示會寫入什麼")
    args = ap.parse_args()

    data = load()

    if args.list or not args.entries:
        if not data:
            print("還沒有任何瀏覽數紀錄。")
        for handle in sorted(data):
            rows = data[handle]
            print(f"\n{handle}")
            for d in sorted(rows):
                print(f"  {d}  {rows[d]:,}")
        if not args.entries:
            if not args.list:
                ap.print_help()
            return

    targets = alt_targets()
    date = args.date or taipei_today()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise SystemExit(f"日期格式要是 YYYY-MM-DD：{date}")

    written = []
    for entry in args.entries:
        if "=" not in entry:
            raise SystemExit(f"格式要是 帳號=瀏覽數：{entry}")
        name, raw = entry.split("=", 1)
        handle = resolve(name, targets)
        value = parse_count(raw)
        old = data.get(handle, {}).get(date)
        data.setdefault(handle, {})[date] = value
        written.append((handle, value, old))

    if args.dry:
        print(f"（試跑，沒有寫入）{date}")
    else:
        save(data)
        print(f"已寫入 {STORE}")
    for handle, value, old in written:
        note = f"（原本 {old:,}，已覆蓋）" if old is not None and old != value else ""
        print(f"  {date}  {handle:20} {value:>9,} {note}")


if __name__ == "__main__":
    sys.exit(main())
