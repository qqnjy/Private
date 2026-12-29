import os
import asyncio
from models import supabase
from scraper import parse_followers, fetch_threads_profile
from datetime import datetime, timedelta

OBSIDIAN_VAULT_PATH = r"F:\QQN\QQN"
OBSIDIAN_FILE_NAME = "粉絲團數據.md"

def update_obsidian_note(platform, name, followers):
    try:
        file_path = os.path.join(OBSIDIAN_VAULT_PATH, OBSIDIAN_FILE_NAME)
        today = datetime.now().strftime("%Y-%m-%d")
        log_entry = f"| {today} | {platform.upper()} | {name} | {followers:,} |\n"
        
        if not os.path.exists(file_path):
            with open(file_path, "w", encoding="utf-8") as f:
                f.write("# 粉絲團每日追蹤數據\n\n")
                f.write("| 日期 | 平台 | 粉絲團名稱 | 粉絲數 |\n")
                f.write("| --- | --- | --- | --- |\n")
                
        with open(file_path, "a", encoding="utf-8") as f:
            f.write(log_entry)
        print(f"成功寫入 Obsidian: {name} ({followers})")
    except Exception as e:
        print(f"寫入 Obsidian 失敗: {e}")


ALT_VIEWS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "data", "alt_views.json")


def record_alt_views(target, views):
    """Keep 最近瀏覽次數 beside the follower history.

    It lives in a file rather than the records table because that table has
    only a followers column, and the figure is a rolling total Threads
    recomputes rather than a daily count — one reading per day is the most
    that is meaningful.
    """
    import json
    handle = (target.get("url") or "").rstrip("/").split("@")[-1]
    today = (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d")
    try:
        data = {}
        if os.path.exists(ALT_VIEWS):
            with open(ALT_VIEWS, encoding="utf-8") as f:
                data = json.load(f)
        data.setdefault(handle, {})[today] = views
        os.makedirs(os.path.dirname(ALT_VIEWS), exist_ok=True)
        with open(ALT_VIEWS, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
        print(f"  瀏覽數 {views:,} 已記錄 ({handle})")
    except Exception as e:
        print(f"  瀏覽數寫入失敗 ({handle}): {e}")


ALT_POSTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "data", "alt_posts.json")


def record_alt_posts(target, posts):
    """Snapshot每篇貼文的讚／留言／轉發／分享.

    Shares are cumulative per post, and only the posts still rendered on the
    profile come back each morning. Storing one row per post per day — rather
    than a daily sum — is what makes "今天多了幾次分享" computable: a sum would
    shrink on its own the day an old post scrolls out of reach and look like
    a loss. Posts already recorded keep their history either way.
    """
    import json
    handle = (target.get("url") or "").rstrip("/").split("@")[-1]
    today = (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d")
    try:
        data = {"meta": {}, "daily": {}}
        if os.path.exists(ALT_POSTS):
            with open(ALT_POSTS, encoding="utf-8") as f:
                data = json.load(f)
        data.setdefault("meta", {}).setdefault(handle, {})
        day = data.setdefault("daily", {}).setdefault(handle, {}).setdefault(today, {})
        for p in posts:
            data["meta"][handle][p["code"]] = {
                "url": p.get("url"), "excerpt": p.get("excerpt") or "",
                # keep the first day it was seen so new posts are identifiable
                "first_seen": data["meta"][handle].get(p["code"], {}).get("first_seen", today),
            }
            day[p["code"]] = [p["likes"], p["comments"], p["reposts"], p["shares"]]
        os.makedirs(os.path.dirname(ALT_POSTS), exist_ok=True)
        with open(ALT_POSTS, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        total = sum(p["shares"] for p in posts)
        print(f"  貼文 {len(posts)} 篇、分享合計 {total:,} 已記錄 ({handle})")
    except Exception as e:
        print(f"  貼文寫入失敗 ({handle}): {e}")


def run_all_scrapes():
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        
    print(f"開始自動排程抓取數據: {datetime.now()}")
    
    targets_res = supabase.table("targets").select("*").execute()
    targets = targets_res.data
    
    # 找出目前 records 中最大的 ID
    try:
        max_id_res = supabase.table("records").select("id").order("id", desc=True).limit(1).execute()
        next_id = max_id_res.data[0]["id"] + 1 if max_id_res.data else 1
    except Exception as e:
        print(f"無法取得 MAX(id): {e}")
        next_id = 999999
    
    for t in targets:
        print(f"正在抓取: {t['name']} ({t['platform']})")
        try:
            if t['platform'] == 'threads':
                # one render gets both numbers; 最近瀏覽次數 only comes back
                # when threads_login.py has saved a session
                profile = asyncio.run(fetch_threads_profile(t['url']))
                followers = profile['followers']
                if profile.get('views') is not None:
                    record_alt_views(t, profile['views'])
                # unlike 瀏覽數 these need no login, so they keep coming even
                # after the saved session expires
                if profile.get('posts'):
                    record_alt_posts(t, profile['posts'])
            else:
                followers = asyncio.run(parse_followers(t['platform'], t['url']))
            if followers >= 0:
                record_data = {"id": next_id, "target_id": t['id'], "followers": followers}
                supabase.table("records").insert(record_data).execute()
                update_obsidian_note(t['platform'], t['name'], followers)
                next_id += 1
            else:
                print(f"抓取失敗: {t['name']}")
        except Exception as e:
            print(f"Scrape error for {t['name']}: {e}")
            
    print(f"自動排程抓取結束: {datetime.now()}")

if __name__ == "__main__":
    run_all_scrapes()
