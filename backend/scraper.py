import asyncio
import os
from playwright.async_api import async_playwright
import re

async def parse_followers(platform: str, url: str) -> int:
        try:
            followers_count = -1
            
            # API Token
            api_token = "EAAS4y3XjCTUBRiczcPVb3OcOTZCdQ3V1dZBZAyMU7cKyetezPl0W4Pb1WWT7S8uC9dC5k8anqv2DZAGh3cPPVZBwtNYgOJ1DtX5jeCFN5AsZAS4zuXGw3HUvG0Q1BcTbKUWiZAOtvyjz7p2fTuVmTyP7AJexYqhHE9mQZBJcmgm4mBgYrjSRXzBWXmkHgSOzzmWkGgZDZD"
            base_ig_id = "17841406145440438" # mjstar_371 (做為 business_discovery 查詢的跳板)

            if platform == 'ig':
                # 從網址取出 IG 帳號 (例如 https://www.instagram.com/mjstar_371/)
                username = url.strip('/').split('/')[-1].split('?')[0]
                if username:
                    import urllib.request
                    import json
                    api_url = f"https://graph.facebook.com/v19.0/{base_ig_id}?fields=business_discovery.username({username}){{followers_count}}&access_token={api_token}"
                    req = urllib.request.Request(api_url)
                    try:
                        with urllib.request.urlopen(req) as response:
                            data = json.loads(response.read().decode('utf-8'))
                            followers_count = data.get('business_discovery', {}).get('followers_count', -1)
                    except Exception as e:
                        print(f"IG Graph API Error: {e}")
                else:
                    print("無法從網址解析出 IG Username")
            
            elif platform == 'fb':
                # 從網址解析 username 或是 page_id
                page_id_or_name = None
                if "profile.php?id=" in url:
                    match = re.search(r'id=(\d+)', url)
                    if match:
                        page_id_or_name = match.group(1)
                else:
                    page_id_or_name = url.strip('/').split('?')[0].split('/')[-1]

                if page_id_or_name:
                    import urllib.request
                    import json
                    api_url = f"https://graph.facebook.com/v19.0/{page_id_or_name}?fields=followers_count&access_token={api_token}"
                    req = urllib.request.Request(api_url)
                    try:
                        with urllib.request.urlopen(req) as response:
                            data = json.loads(response.read().decode('utf-8'))
                            followers_count = data.get('followers_count', -1)
                    except Exception as e:
                        print(f"FB Graph API Error: {e}")
                else:
                    print("無法從網址解析出 FB 粉絲團 ID 或 Username")

            elif platform in ['threads', 'yt']:
                if platform == 'threads':
                    followers_count = await parse_threads_followers(url)
                else:
                    async with async_playwright() as p:
                        # 啟動瀏覽器
                        browser = await p.chromium.launch(headless=True)
                        context = await browser.new_context(
                            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                            locale="zh-TW"
                        )
                        page = await context.new_page()
                        
                        try:
                            if platform == 'yt':
                                # YT 用 Playwright 抓
                                await page.goto(url, timeout=40000, wait_until="domcontentloaded")
                                await page.wait_for_timeout(4000)
                                # inner_text("body") started coming back empty
                                # in headless — YouTube renders the header
                                # outside it — and every channel silently
                                # logged as a failure from 12/16. The count is
                                # in the served HTML either way, so read that
                                # and keep the text as a fallback.
                                html = await page.content()
                                text = await page.inner_text("body")
                                for source in (html, text):
                                    if not source:
                                        continue
                                    match = re.search(r'([\d\.,]+\s*[KMBkmb萬]?)\s*(?:位)?訂閱者', source)
                                    if not match:
                                        match = re.search(r'([\d\.,]+\s*[KMBkmb]?)\s*subscribers',
                                                          source, re.IGNORECASE)
                                    if match:
                                        followers_count = parse_number_str(
                                            match.group(1).replace(" ", ""))
                                        break
                        finally:
                            await browser.close()
                    
            return followers_count
            
        except Exception as e:
            print(f"Error scraping {url}: {e}")
            return -1


THREADS_STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "data", "threads_state.json")


# Threads marks each action with an <svg><title>讚|回覆|轉發|分享</title>; the
# number sits in the role=button that wraps it, and is absent (not 0) when
# nobody has acted. Reading the icon's own label is the only unambiguous way:
# the footer prints a bare run of numbers, so "60 3 1" could be likes 60 /
# replies 3 / reposts 1 or likes 60 / replies 3 / shares 1 depending on which
# icons happen to carry a count that day.
_POSTS_JS = r"""
() => {
  const WANT = {'讚':'likes','Like':'likes','回覆':'comments','Reply':'comments',
                '轉發':'reposts','Repost':'reposts','分享':'shares','Share':'shares'};
  const out = [];
  const seen = new Set();
  document.querySelectorAll('div[data-pressable-container="true"]').forEach(el => {
    const a = el.querySelector('a[href*="/post/"]');
    if (!a) return;
    const code = (a.getAttribute('href').match(/\/post\/([A-Za-z0-9_-]+)/) || [])[1];
    if (!code || seen.has(code)) return;
    const counts = {};
    let found = 0;
    el.querySelectorAll('[role="button"]').forEach(b => {
      const t = b.querySelector(':scope > svg > title, :scope svg > title');
      if (!t) return;
      const key = WANT[t.textContent.trim()];
      if (!key || key in counts) return;
      const txt = (b.innerText || '').trim();
      counts[key] = txt ? txt : '0';
      found++;
    });
    if (!found) return;               // a quoted card, not one of our posts
    seen.add(code);
    const skip = /^(\d[\d.,]*[KM萬]?|\/|·|\d+\s*(天|小時|分鐘|秒|週)|\d{4}-\d{2}-\d{2})$/;
    const body = (el.innerText || '').split('\n').map(s => s.trim())
        .filter(s => s && !skip.test(s)).slice(1).join(' ');
    out.push({code, url: 'https://www.threads.com' + a.getAttribute('href'),
              excerpt: body.slice(0, 60), ...counts});
  });
  return out;
}
"""


async def fetch_threads_profile(url: str) -> dict:
    """Follower count, and 最近瀏覽次數 when a saved login is available.

    Two quirks drive the shape of this. First, the og:description meta tag
    is cheap but wrong twice over: it lags the real count by a few (341 vs
    the 349 the page itself shows) and it rounds anything large (明星3缺1
    came back as a flat 25000 three days running, so daily deltas were
    invisible). Render the profile instead and read the number it prints,
    keeping the meta tag only where it is the less rounded of the two.

    Second, 最近瀏覽次數 sits next to the follower count on the profile but
    Threads renders it only for a logged-in viewer. threads_login.py saves a
    session to data/threads_state.json; without that file the views come
    back None and the follower count is unaffected.
    """
    url = url.replace("threads.net", "threads.com")
    count, views, posts = -1, None, []
    state = THREADS_STATE if os.path.exists(THREADS_STATE) else None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                locale="zh-TW",
                storage_state=state,
            )
            page = await context.new_page()
            try:
                await page.goto(url, timeout=30000, wait_until="domcontentloaded")
                await page.wait_for_timeout(3500)
                text = await page.inner_text("body")
                m = re.search(r'([\d\.,]+\s*[KMBkmb萬]?)\s*位粉絲', text)
                if not m:
                    m = re.search(r'([\d\.,]+\s*[KMBkmb]?)\s*followers', text, re.IGNORECASE)
                if m:
                    count = parse_number_str(m.group(1).replace(" ", ""))
                vm = re.search(r'([\d\.,]+\s*[KMBkmb萬]?)\s*次最近瀏覽次數', text)
                if not vm:
                    vm = re.search(r'([\d\.,]+\s*[KMBkmb]?)\s*recent views', text, re.IGNORECASE)
                if vm:
                    views = parse_number_str(vm.group(1).replace(" ", ""))
                # Only what the profile has rendered is visible here, so scroll
                # once for a few more posts; anything older keeps whatever was
                # recorded while it was still on screen.
                try:
                    await page.mouse.wheel(0, 4000)
                    await page.wait_for_timeout(2500)
                    for row in await page.evaluate(_POSTS_JS):
                        posts.append({
                            "code": row["code"],
                            "url": row.get("url"),
                            "excerpt": row.get("excerpt") or "",
                            "likes": parse_number_str(str(row.get("likes", 0))),
                            "comments": parse_number_str(str(row.get("comments", 0))),
                            "reposts": parse_number_str(str(row.get("reposts", 0))),
                            "shares": parse_number_str(str(row.get("shares", 0))),
                        })
                except Exception as e:
                    print(f"Threads posts error: {e}")
            finally:
                await browser.close()
    except Exception as e:
        print(f"Threads render error: {e}")

    meta = None
    try:
        import urllib.request
        req = urllib.request.Request(url.replace("threads.com", "threads.net"),
                                     headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as r:
            html = r.read().decode('utf-8', 'ignore')
        m = re.search(r'og:description"\s+content="([^"]+)"', html)
        if m:
            fm = re.search(r'([\d\.,]+[KMBkmb萬]?)\s*(?:[Ff]ollowers|位粉絲)', m.group(1))
            if fm:
                meta = parse_number_str(fm.group(1))
    except Exception as e:
        print(f"Threads meta fallback error: {e}")

    if meta is not None:
        if count < 0:
            print("Threads: render gave nothing, used meta tag")
            count = meta
        elif (meta > 0 and count >= 10000
              and _rounding_step(count) > _rounding_step(meta)):
            # Only above 10,000, where the page switches to 萬 and rounds hard
            # (「2 萬」 against the meta tag's 2.5萬). Below that the rendered
            # number is exact, and comparing trailing zeros picked the stale
            # meta tag whenever a true count happened to end in 0 — 好康分享
            # really was 350 on 12/24 and got logged as 341.
            print(f"Threads: meta {meta} is finer than rendered {count}")
            count = meta

    return {"followers": count, "views": views, "posts": posts,
            "logged_in": state is not None}


async def parse_threads_followers(url: str) -> int:
    return (await fetch_threads_profile(url))["followers"]


def _rounding_step(n: int) -> int:
    """How coarsely a count looks rounded: 349 -> 1, 20000 -> 10000."""
    if n <= 0:
        return 1
    step = 1
    while n % (step * 10) == 0:
        step *= 10
    return step


def parse_number_str(num_str: str) -> int:
    num_str = num_str.upper().replace(',', '')
    multiplier = 1
    if 'K' in num_str:
        multiplier = 1000
        num_str = num_str.replace('K', '')
    elif 'M' in num_str:
        multiplier = 1000000
        num_str = num_str.replace('M', '')
    elif 'B' in num_str:
        multiplier = 1000000000
        num_str = num_str.replace('B', '')
    elif '萬' in num_str:
        multiplier = 10000
        num_str = num_str.replace('萬', '')
        
    try:
        return int(float(num_str) * multiplier)
    except:
        return 0
