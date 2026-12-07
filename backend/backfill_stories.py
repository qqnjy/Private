# -*- coding: utf-8 -*-
"""Backfill weekly FB story totals into data/story_history.json.

The Graph /stories edge answers retroactively (history back to 2020), so a
week that was never reported can still be filled in afterwards. Each run
refetches the given range and overwrites those weeks.

    python backfill_stories.py                       # last 12 full weeks
    python backfill_stories.py 2026-09-14 2026-12-06 # explicit range
    python backfill_stories.py 2026-09-14 2026-12-06 "滿貫大亨"

Dates are snapped back to the Monday of their week.
"""
import sys
from datetime import datetime, timedelta

from fb_api import (find_page_by_brand, fetch_fb_stories, _story_totals,
                    save_story_week)

DEFAULT_BRAND = "滿貫大亨"


def monday(d: datetime) -> datetime:
    return d - timedelta(days=d.weekday())


def main(argv: list[str]) -> int:
    brand = argv[2] if len(argv) > 2 else DEFAULT_BRAND
    if len(argv) > 1:
        start = monday(datetime.strptime(argv[0], "%Y-%m-%d"))
        end = monday(datetime.strptime(argv[1], "%Y-%m-%d"))
    else:
        end = monday(datetime.now()) - timedelta(days=7)
        start = end - timedelta(days=7 * 11)

    page = find_page_by_brand(brand)
    if not page or not page.get("page_token"):
        print(f"no page token for {brand}")
        return 1

    ws = start
    while ws <= end:
        we = ws + timedelta(days=6)
        a, b = ws.strftime("%Y-%m-%d"), we.strftime("%Y-%m-%d")
        st = fetch_fb_stories(page["page_id"], page["page_token"], a, b, brand)
        t = _story_totals(st)
        save_story_week(brand, a, t)
        print(f"{a}~{b}  {t['count']:>3} 則  瀏覽次數 {t['views']:>6,}  "
              f"瀏覽者 {t['viewers']:>6,}  互動 {t['engagement']:>3}  "
              f"平均每則 {t['avg_view']:>6,.0f}")
        ws += timedelta(days=7)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
