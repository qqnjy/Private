# -*- coding: utf-8 -*-
"""Fill in the FB 圖片／相簿 view counts the Graph API will not give us.

Graph only reports views for videos, so every week the photo and album posts
come back with total_views = None and have to be copied out of Business Suite
(貼文與限時動態總覽). Rows touched here are flagged metrics._manual_override
so a later refetch cannot wipe them (see posts_repo.MANUAL_PROTECTED_KEYS).

Times are Taipei, the way Business Suite shows them; the DB stores UTC.

    python set_manual_views.py 滿貫大亨 "12/07 10:49=1835/1145" "12/09 12:00=2410/1478"

Each argument is 時間=瀏覽次數[/瀏覽者]. Pass --dry to preview.
"""
import sys
from datetime import datetime, timedelta

from models import supabase

TAIPEI_OFFSET = timedelta(hours=8)


def to_utc_prefix(stamp: str, year: int) -> str:
    """'12/07 10:49' (Taipei) -> '2026-12-07T02:49' (UTC), as stored."""
    dt = datetime.strptime(f"{year}/{stamp}", "%Y/%m/%d %H:%M") - TAIPEI_OFFSET
    return dt.strftime("%Y-%m-%dT%H:%M")


def main(argv: list[str]) -> int:
    dry = "--dry" in argv
    argv = [a for a in argv if a != "--dry"]
    if len(argv) < 2:
        print(__doc__)
        return 1
    brand, specs = argv[0], argv[1:]

    rows = supabase.table("posts").select("id, created_at, metrics, message") \
        .eq("brand_name", brand).eq("platform", "fb").execute().data or []
    by_time = {r["created_at"][:16]: r for r in rows}
    year = datetime.now().year

    for spec in specs:
        stamp, _, nums = spec.partition("=")
        views, _, viewers = nums.partition("/")
        key = to_utc_prefix(stamp.strip(), year)
        row = by_time.get(key)
        if not row:
            print(f"✗ {stamp}：找不到貼文（對應 UTC {key}）")
            continue
        m = dict(row.get("metrics") or {})
        m["total_views"] = int(views)
        if viewers:
            m["unique_viewers"] = int(viewers)
        m["_manual_override"] = True
        msg = (row.get("message") or "").splitlines()[0][:24]
        print(f"{'(dry) ' if dry else ''}✓ {stamp} → {int(views):,}"
              f"{'／' + f'{int(viewers):,}' if viewers else ''}｜{msg}")
        if not dry:
            supabase.table("posts").update({"metrics": m}).eq("id", row["id"]).execute()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
