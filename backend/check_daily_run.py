# -*- coding: utf-8 -*-
"""Say in plain Chinese whether this morning's scrape actually worked.

The scrape can fail while still exiting 0 — that is how five YouTube
channels went nine days without anyone noticing. This checks the data
that should have landed, not the exit code, and writes a short verdict
to 每日檢查結果.txt in the project folder.

Run by run_auto_scrape.bat after the scrape. Needs nobody to read a log.
"""
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
OUT = os.path.join(REPO, "每日檢查結果.txt")
VIEWS = os.path.join(HERE, "data", "alt_views.json")
SESSION = os.path.join(HERE, "data", "threads_state.json")

sys.path.insert(0, HERE)
from models import supabase

GROUPS = {
    "YouTube": range(18, 23),
    "Threads 小號": range(23, 29),
    "Facebook": [1, 2, 3, 4, 9, 11],
    "Instagram": [5, 6, 7, 8, 10, 12],
}


def taipei_today() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d")


def main() -> int:
    today = taipei_today()
    names = {t["id"]: t["name"] for t in
             supabase.table("targets").select("id,name").execute().data}

    rows = supabase.table("records").select("target_id,followers,scraped_at") \
        .gte("scraped_at", f"{today}T00:00:00+00:00").execute().data
    got = {}
    for r in rows:
        got[r["target_id"]] = r["followers"]

    lines, problems = [], []

    for label, ids in GROUPS.items():
        missing = [names.get(i, str(i)) for i in ids if i not in got]
        if missing:
            problems.append(f"{label} 有 {len(missing)} 個沒抓到：{'、'.join(missing)}")
            lines.append(f"✗ {label}：{len(ids) - len(missing)}/{len(ids)} 個有數字")
        else:
            lines.append(f"✓ {label}：{len(ids)} 個都有數字")

    # views need the saved Threads login, and that expires
    views_today = 0
    if os.path.exists(VIEWS):
        with io.open(VIEWS, encoding="utf-8") as f:
            store = json.load(f)
        views_today = sum(1 for rows_ in store.values() if today in rows_)
    if views_today >= 6:
        lines.append(f"✓ 小號瀏覽數：{views_today} 個有記錄")
    elif not os.path.exists(SESSION):
        lines.append("✗ 小號瀏覽數：沒有登入檔")
        problems.append("Threads 登入檔不見了，請重跑 threads_login.py")
    else:
        lines.append(f"✗ 小號瀏覽數：只有 {views_today} 個有記錄")
        problems.append("Threads 登入可能過期了，請重跑 threads_login.py 重新登入一次")

    header = f"每日排程檢查　{today}\n" + "=" * 34
    if problems:
        body = ("\n\n⚠ 有問題，要處理：\n"
                + "\n".join(f"  - {p}" for p in problems))
    else:
        body = "\n\n全部正常，不用做任何事。"

    text = header + "\n" + "\n".join(lines) + body + "\n"
    io.open(OUT, "w", encoding="utf-8").write(text)
    print(text)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
