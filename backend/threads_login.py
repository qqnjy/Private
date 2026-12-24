# -*- coding: utf-8 -*-
"""Save a Threads login so the daily scrape can read 最近瀏覽次數.

Threads puts 最近瀏覽次數 next to the follower count on the public profile,
but only renders it for a logged-in viewer. This opens a browser window,
waits for you to log in yourself, and saves the resulting session to
data/threads_state.json for scraper.py to reuse.

    python threads_login.py            # log in and save
    python threads_login.py --check    # is the saved session still good?
    python threads_login.py --clear    # delete the saved session

Your password is never typed, read or stored by this script — you log in in
the window yourself. What is saved is the session cookie, which is enough to
act as your account, so the file stays out of git. It expires eventually;
rerun this when --check says it has.
"""
import argparse
import asyncio
import os
import re
import sys
import time

from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "data", "threads_state.json")
PROBE = "https://www.threads.com/@tmdigs888"   # any profile with views showing


async def login(minutes: int = 20) -> int:
    """Open a window, wait for the login to happen, then save the session.

    The first version asked the user to press Enter in the terminal when
    done and timed out waiting for it — the window is where the attention
    is, not the shell. Watch for the session cookie instead, so there is
    nothing to come back and confirm.
    """
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(locale="zh-TW")
        page = await context.new_page()
        await page.goto("https://www.threads.com/login", wait_until="domcontentloaded")

        print("瀏覽器已開啟，請在視窗裡自行登入 Threads。")
        print("（密碼請自己輸入，這支程式不會讀也不會存密碼）")
        print(f"登入完成後不用回來按任何鍵，我會自己偵測。最多等 {minutes} 分鐘…\n")

        deadline = time.time() + minutes * 60
        logged_in = False
        while time.time() < deadline:
            try:
                cookies = await context.cookies()
            except Exception:
                print("\n視窗被關掉了，沒有存檔。請重跑一次。")
                return 1
            if any(c["name"] == "sessionid" and c["value"] for c in cookies):
                logged_in = True
                break
            left = int(deadline - time.time())
            print(f"\r  等待登入中… 還有 {left // 60}:{left % 60:02d}   ", end="", flush=True)
            await asyncio.sleep(3)

        print()
        if not logged_in:
            print("時間到，還沒偵測到登入，沒有存檔。請重跑一次。")
            await browser.close()
            return 1

        print("偵測到登入，正在確認抓不抓得到瀏覽數…")
        await page.goto(PROBE, wait_until="domcontentloaded")
        await page.wait_for_timeout(4000)
        text = await page.inner_text("body")
        m = re.search(r'([\d\.,]+\s*[KMBkmb萬]?)\s*次最近瀏覽次數', text)

        await context.storage_state(path=STATE)
        await browser.close()

    if m:
        print(f"\n登入狀態已存到 {STATE}")
        print(f"測試頁面讀到「{m.group(1).strip()}次最近瀏覽次數」，抓得到。")
        print("明天早上 8:00 的排程就會連瀏覽數一起抓。")
        return 0
    print(f"\n已存檔到 {STATE}，但在測試頁面上還是看不到「最近瀏覽次數」。")
    print("先跑 python threads_login.py --check 確認。")
    return 2


async def check() -> int:
    if not os.path.exists(STATE):
        print("還沒有存過登入狀態，請先跑：python threads_login.py")
        return 1
    from scraper import fetch_threads_profile
    data = await fetch_threads_profile(PROBE)
    print(f"測試 {PROBE}")
    print(f"  粉絲數：{data['followers']}")
    print(f"  最近瀏覽次數：{data['views'] if data['views'] is not None else '讀不到'}")
    if data["views"] is None:
        print("\n登入狀態應該是過期了，重跑 python threads_login.py 再登一次。")
        return 1
    print("\n登入狀態正常。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--check", action="store_true", help="確認存下來的登入還有沒有效")
    ap.add_argument("--clear", action="store_true", help="刪掉存下來的登入")
    args = ap.parse_args()

    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    if args.clear:
        if os.path.exists(STATE):
            os.remove(STATE)
            print(f"已刪除 {STATE}")
        else:
            print("本來就沒有存檔。")
        return 0

    return asyncio.run(check() if args.check else login())


if __name__ == "__main__":
    sys.exit(main())
