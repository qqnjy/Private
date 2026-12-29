from fastapi import FastAPI, HTTPException, BackgroundTasks, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from urllib.parse import quote
from scraper import parse_followers
from pydantic import BaseModel
import contextlib
import json
import os
from datetime import datetime, timedelta
from models import supabase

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
    except Exception as e:
        print(f"寫入 Obsidian 失敗: {e}")

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/followers/month")
def api_follower_month(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), project: str = "tmd"):
    from follower_insights import load_month
    try:
        return load_month(month, project)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="追蹤增減資料尚未建立") from None


class TargetCreate(BaseModel):
    name: str
    url: str
    platform: str

scraping_status = {}

@app.get("/api/targets")
def get_targets():
    # Fetch targets
    targets_res = supabase.table("targets").select("*").execute()
    targets = targets_res.data
    
    # We can fetch latest record for each target. 
    # Supabase select with order and limit per group is hard, so we just fetch all recent records or fetch all and filter in python.
    records_res = supabase.table("records").select("*").order("scraped_at", desc=True).execute()
    
    # Build dictionary for latest records
    latest_records = {}
    for r in records_res.data:
        tid = r["target_id"]
        if tid not in latest_records:
            latest_records[tid] = r

    res = []
    for t in targets:
        latest = latest_records.get(t["id"])
        res.append({
            "id": t["id"],
            "name": t["name"],
            "platform": t["platform"],
            "url": t["url"],
            "tags": t.get("tags") or "",
            "latest_followers": latest["followers"] if latest else None,
            "updated_at": latest["scraped_at"] if latest else None,
            "status": scraping_status.get(t["id"], "idle")
        })
    return res

@app.post("/api/targets")
def add_target(target: TargetCreate):
    # Fix sequence out of sync issue by finding max id manually
    max_id_res = supabase.table("targets").select("id").order("id", desc=True).limit(1).execute()
    new_id = (max_id_res.data[0]["id"] + 1) if max_id_res.data else 1
    
    data = {"id": new_id, "name": target.name, "url": target.url, "platform": target.platform}
    supabase.table("targets").insert(data).execute()
    return {"status": "ok"}

@app.delete("/api/targets/{target_id}")
def delete_target(target_id: int):
    # Supabase on delete cascade is set up in schema, so deleting target deletes records
    supabase.table("targets").delete().eq("id", target_id).execute()
    if target_id in scraping_status:
        del scraping_status[target_id]
    return {"status": "ok"}

def scrape_task_sync(target_id: int, platform: str, url: str, name: str):
    import asyncio
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    
    scraping_status[target_id] = "scraping"
    try:
        followers = asyncio.run(parse_followers(platform, url))
        if followers >= 0:
            inserted = False
            retry_count = 0
            while not inserted and retry_count < 10:
                try:
                    max_id_res = supabase.table("records").select("id").order("id", desc=True).limit(1).execute()
                    new_id = (max_id_res.data[0]["id"] + 1) if max_id_res.data else 1
                    
                    record_data = {"id": new_id, "target_id": target_id, "followers": followers}
                    supabase.table("records").insert(record_data).execute()
                    inserted = True
                except Exception as ex:
                    if '23505' in str(ex):
                        retry_count += 1
                        import time
                        time.sleep(0.5)
                    else:
                        raise ex
            
            update_obsidian_note(platform, name, followers)
            scraping_status[target_id] = "idle"
        else:
            scraping_status[target_id] = "error"
    except Exception as e:
        print(f"Scrape error: {e}")
        scraping_status[target_id] = "error"

@app.post("/api/targets/{target_id}/scrape")
def force_scrape(target_id: int, background_tasks: BackgroundTasks):
    target_res = supabase.table("targets").select("*").eq("id", target_id).execute()
    if not target_res.data:
        raise HTTPException(status_code=404)
    
    target = target_res.data[0]
    scraping_status[target["id"]] = "scraping"
    background_tasks.add_task(scrape_task_sync, target["id"], target["platform"], target["url"], target["name"])
    return {"status": "scraping started in background"}
    
@app.get("/api/targets/{target_id}/history")
def get_history(target_id: int):
    res = supabase.table("records").select("*").eq("target_id", target_id).order("scraped_at").execute()
    return res.data

@app.get("/api/stats/summary")
def get_stats_summary(target_ids: str = None):
    query = supabase.table("targets").select("*")
    if target_ids:
        tids = [int(tid) for tid in target_ids.split(",") if tid.strip().isdigit()]
        if tids:
            query = query.in_("id", tids)
    
    targets_res = query.execute()
    targets = targets_res.data
    
    tids_to_fetch = [t["id"] for t in targets]
    
    records_res = supabase.table("records").select("*").in_("target_id", tids_to_fetch).order("scraped_at", desc=True).execute()
    
    latest_records = {}
    for r in records_res.data:
        tid = r["target_id"]
        if tid not in latest_records:
            latest_records[tid] = r

    total_followers = 0
    platform_stats = {}
    
    for t in targets:
        latest = latest_records.get(t["id"])
        if latest and latest["followers"] > 0:
            total_followers += latest["followers"]
            p = t["platform"]
            platform_stats[p] = platform_stats.get(p, 0) + latest["followers"]

    return {
        "total_followers": total_followers,
        "platform_stats": platform_stats
    }

@app.get("/api/stats/trend")
def get_stats_trend(days: int = 30, target_ids: str = None, start_date: str = None, end_date: str = None):
    query = supabase.table("records").select("*")
    
    if start_date:
        query = query.gte("scraped_at", f"{start_date}T00:00:00+00:00")
    else:
        cutoff = datetime.utcnow() - timedelta(days=days)
        query = query.gte("scraped_at", cutoff.isoformat())
        
    if end_date:
        query = query.lte("scraped_at", f"{end_date}T23:59:59+00:00")
        
    if target_ids:
        tids = [int(tid) for tid in target_ids.split(",") if tid.strip().isdigit()]
        if tids:
            query = query.in_("target_id", tids)
            
    records_res = query.order("scraped_at").execute()
    records = records_res.data
    
    targets_res = supabase.table("targets").select("id, platform").execute()
    target_platforms = {t["id"]: t["platform"] for t in targets_res.data}
    
    # Process into daily stats
    daily_data = {}
    for r in records:
        # Convert string to dt to get date
        dt = datetime.fromisoformat(r["scraped_at"].replace("Z", "+00:00"))
        date_str = dt.strftime("%Y-%m-%d")
        if date_str not in daily_data:
            daily_data[date_str] = {}
        daily_data[date_str][r["target_id"]] = r["followers"]
        
    chart_data = []
    last_known = {}
    sorted_dates = sorted(list(daily_data.keys()))
    
    for d in sorted_dates:
        for tid, followers in daily_data[d].items():
            last_known[tid] = followers
            
        platforms_sum = {}
        for tid, followers in last_known.items():
            p = target_platforms.get(tid)
            if p:
                platforms_sum[p] = platforms_sum.get(p, 0) + followers
                
        daily_total = sum(last_known.values())
        entry = {
            "date": d,
            "total": daily_total
        }
        entry.update(platforms_sum)
        chart_data.append(entry)
        
    return chart_data

@app.get("/api/competitors")
def get_competitors():
    try:
        res = supabase.table("competitor_posts").select("*").order("post_date", desc=True).execute()
        return res.data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/competitors/fetch")
def fetch_competitors():
    import subprocess
    import sys
    try:
        script_path = os.path.join(os.path.dirname(__file__), "fetch_competitors.py")
        result = subprocess.run([sys.executable, script_path], capture_output=True, text=True, cwd=os.path.dirname(__file__))
        if result.returncode == 0:
            return {"status": "success", "message": "資料更新成功", "output": result.stdout}
        else:
            raise HTTPException(status_code=500, detail=f"更新失敗: {result.stderr}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/obsidian/sync_competitors")
def api_sync_competitors_obsidian():
    import subprocess
    import sys
    try:
        script_path = os.path.join(os.path.dirname(__file__), "sync_competitors_obsidian.py")
        result = subprocess.run([sys.executable, script_path], capture_output=True, text=True, cwd=os.path.dirname(__file__))
        if result.returncode == 0:
            return {"status": "success", "message": "Obsidian 同步成功", "output": result.stdout}
        else:
            raise HTTPException(status_code=500, detail=f"同步失敗: {result.stderr}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/obsidian/sync_creators")
def api_sync_creators_obsidian():
    import subprocess
    import sys
    try:
        script_path = os.path.join(os.path.dirname(__file__), "sync_creators_obsidian.py")
        result = subprocess.run([sys.executable, script_path], capture_output=True, text=True, cwd=os.path.dirname(__file__))
        if result.returncode == 0:
            return {"status": "success", "message": "創作者 Obsidian 同步成功", "output": result.stdout}
        else:
            raise HTTPException(status_code=500, detail=f"同步失敗: {result.stderr}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/movies/yahoo")
async def get_yahoo_movies():
    import httpx
    import re
    # We use atmovies since Yahoo has anti-scraping
    url = "http://www.atmovies.com.tw/movie/next/0/"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    
    async with httpx.AsyncClient(follow_redirects=True) as client:
        response = await client.get(url, headers=headers)
        html = response.text

    events = []
    # Split by the date header
    sections = html.split('<h2 class="major">')
    for sec in sections[1:]:
        date_match = re.search(r'<span>(.*?)</span>', sec)
        if date_match:
            # Format to YYYY-MM-DD
            date_str = date_match.group(1).replace('/', '-').strip()
            # Extract movie titles under this date
            names = re.findall(r'<div class="filmtitle"><a[^>]*>(.*?)</a></div>', sec)
            for name in names:
                events.append({
                    "name": f"🎬 {name.strip()}",
                    "date": date_str
                })
            
    return events

from pydantic import BaseModel
class ReportRequest(BaseModel):
    brand_name: str
    notes: str
    followers_growth_fb: int
    followers_growth_ig: int
    followers_growth_threads: int = 0

@app.get("/api/posts/week")
def api_posts_week(brand_name: str, start_date: str, end_date: str, refresh: bool = False):
    try:
        from fb_api import fetch_weekly_posts
        from posts_repo import get_cached_posts, save_posts

        if not refresh:
            cached = get_cached_posts(brand_name, start_date, end_date)
            if cached and (cached.get("fb") or cached.get("ig")):
                # Need matched_page hint too; reuse a lightweight lookup
                from fb_api import find_page_by_brand
                page = find_page_by_brand(brand_name)
                matched = None
                if page:
                    matched = {"page_id": page["page_id"], "name": page["name"], "ig_user_id": page.get("ig_user_id")}
                return {
                    "matched_page": matched,
                    "fb": cached["fb"],
                    "ig": cached["ig"],
                    "fetched_at": cached.get("fetched_at"),
                    "from_cache": True,
                }

        live = fetch_weekly_posts(brand_name, start_date, end_date)
        try:
            save_posts(brand_name, start_date, end_date, live.get("fb") or [], live.get("ig") or [])
        except Exception as save_err:
            print(f"posts cache save failed: {save_err}")
        live["from_cache"] = False
        return live
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/brand/meta")
def api_brand_meta(brand_name: str):
    try:
        from fb_api import fetch_brand_meta
        return fetch_brand_meta(brand_name)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/fb/pages")
def api_fb_pages():
    try:
        from fb_api import list_managed_pages
        # Don't leak page_token to the frontend
        pages = [{"page_id": p["page_id"], "name": p["name"], "ig_user_id": p.get("ig_user_id")} for p in list_managed_pages()]
        return pages
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class SummarizeRequest(BaseModel):
    prompt: str


@app.post("/api/summarize")
def api_summarize(req: SummarizeRequest):
    """Generic LLM passthrough — used by the 報告文字化工具 page.

    Uses a 128K-context model because this endpoint ingests whole decks: a
    127-slide monthly report is ~33k tokens, which overflows the 32K models.
    """
    try:
        from ai_reporter import client, LONG_CONTEXT_MODEL
        prompt = (req.prompt or "").strip()
        if not prompt:
            raise HTTPException(status_code=400, detail="prompt is empty")

        # Rough guard: CJK runs ~1 token/char, so keep well under the 128K window
        # after leaving room for the reply. Trim the middle, keeping the head
        # (instructions + early slides) and tail (summary/KPI slides).
        MAX_CHARS = 110_000
        if len(prompt) > MAX_CHARS:
            head = prompt[: int(MAX_CHARS * 0.7)]
            tail = prompt[-int(MAX_CHARS * 0.3):]
            prompt = head + "\n\n…（中間內容過長已省略）…\n\n" + tail

        response = client.chat.completions.create(
            model=LONG_CONTEXT_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=3500,
        )
        return {"text": (response.choices[0].message.content or "").strip()}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/report/cached")
def api_report_cached(brand_name: str, start_date: str, end_date: str):
    """Return a previously-generated report if cached. 404 if none."""
    try:
        from reports_repo import get_cached_report
        cached = get_cached_report(brand_name, start_date, end_date)
        if not cached or not cached.get("outline"):
            raise HTTPException(status_code=404, detail="no cached report")
        return {
            "status": "success",
            "report": cached["outline"],
            "slides": cached.get("slides"),
            "from_cache": True,
            "generated_at": cached.get("generated_at"),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class ReportRequestExt(ReportRequest):
    start_date: str | None = None
    end_date: str | None = None
    refresh: bool = False


@app.post("/api/generate-report")
def api_generate_report(req: ReportRequestExt):
    try:
        from reports_repo import get_cached_report, save_report

        # Cache hit short-circuits the LLM call (saves tokens)
        if req.start_date and req.end_date and not req.refresh:
            cached = get_cached_report(req.brand_name, req.start_date, req.end_date)
            if cached and cached.get("outline"):
                return {
                    "status": "success",
                    "report": cached["outline"],
                    "slides": cached.get("slides"),
                    "from_cache": True,
                    "generated_at": cached.get("generated_at"),
                }

        from ai_reporter import generate_weekly_report
        from posts_repo import get_cached_posts as _get_cached_posts, save_posts as _save_posts
        from datetime import datetime as _dt, timedelta as _td

        def _ensure_week_cached(brand, ws, we):
            """Hit cache first; if miss, pull from Graph and persist. Returns the weekly dict."""
            from fb_api import fetch_weekly_posts
            cached = _get_cached_posts(brand, ws, we)
            if cached and (cached.get("fb") or cached.get("ig")):
                return cached
            weekly = fetch_weekly_posts(brand, ws, we)
            try:
                _save_posts(brand, ws, we, weekly.get("fb") or [], weekly.get("ig") or [])
            except Exception as save_err:
                print(f"posts cache save failed for {ws}~{we}: {save_err}")
            return weekly

        notes = req.notes or ""
        SEP = chr(10) * 2
        if req.start_date and req.end_date:
            try:
                from fb_api import (top_posts_summary, wow_summary,
                                    fan_trend_summary, baseline_summary,
                                    platform_overlap_summary,
                                    posting_pattern_summary)
                from posts_repo import get_week_summary
                weekly = _ensure_week_cached(req.brand_name, req.start_date, req.end_date)
                prev_ws = prev_we = None

                # Also warm up last week's cache so the PPT comparison table has data.
                # Best-effort: if it fails (e.g. rate limit), don't block report.
                try:
                    start_d = _dt.strptime(req.start_date, "%Y-%m-%d").date()
                    end_d = _dt.strptime(req.end_date, "%Y-%m-%d").date()
                    prev_ws = (start_d - _td(days=7)).isoformat()
                    prev_we = (end_d - _td(days=7)).isoformat()
                    _ensure_week_cached(req.brand_name, prev_ws, prev_we)
                except Exception as prev_err:
                    print(f"prev-week warmup failed: {prev_err}")

                # WoW block first: the outline leads with change rates.
                if prev_ws:
                    try:
                        wow = wow_summary(
                            get_week_summary(req.brand_name, req.start_date, req.end_date),
                            get_week_summary(req.brand_name, prev_ws, prev_we),
                        )
                        if wow:
                            notes = (notes + "\n\n" if notes else "") + wow
                    except Exception as wow_err:
                        print(f"WoW summary failed: {wow_err}")

                try:
                    trend = fan_trend_summary(req.brand_name, req.end_date)
                    if trend:
                        notes = (notes + "\n\n" if notes else "") + trend
                except Exception as trend_err:
                    print(f"fan trend failed: {trend_err}")

                # Gross follows/unfollows + cross-brand benchmark. The report is
                # read by the ops team, so it has to distinguish a churn problem
                # from an acquisition one.
                try:
                    from follower_insights import acquisition_summary
                    acq = acquisition_summary(req.brand_name, req.start_date, req.end_date)
                    if acq:
                        notes = (notes + "\n\n" if notes else "") + acq
                except Exception as acq_err:
                    print(f"acquisition summary failed: {acq_err}")

                # Did the posting calendar / GEO copy move anything?
                try:
                    bl = baseline_summary(req.brand_name, req.start_date, req.end_date)
                    if bl:
                        notes = (notes + "\n\n" if notes else "") + bl
                except Exception as bl_err:
                    print(f"baseline summary failed: {bl_err}")

                # Weekday / time slot / theme / prize type only separate over
                # months, so a single week's data cannot surface them.
                try:
                    pat = posting_pattern_summary(req.brand_name, req.end_date)
                    if pat:
                        notes = (notes + SEP if notes else "") + pat
                except Exception as pat_err:
                    print(f"posting pattern failed: {pat_err}")

                try:
                    ov = platform_overlap_summary(req.brand_name, req.start_date, req.end_date)
                    if ov:
                        notes = (notes + SEP if notes else "") + ov
                except Exception as ov_err:
                    print(f"platform overlap failed: {ov_err}")

                # GEO is only observable through the manual AI-answer audit;
                # surface the latest round so the report stops saying only
                # that nothing can be verified.
                try:
                    from geo_audit_summary import load as _geo_load, summarise as _geo_sum
                    _rows, _qs = _geo_load()
                    if _rows:
                        notes = (notes + SEP if notes else "") + _geo_sum(_rows, _qs)
                except Exception as geo_err:
                    print(f"geo audit summary failed: {geo_err}")

                summary = top_posts_summary(weekly, top_n=5)
                if summary:
                    notes = (notes + "\n\n" if notes else "") + summary
            except Exception as fb_err:
                print(f"FB posts fetch failed: {fb_err}")

        result = generate_weekly_report(
            req.brand_name, notes,
            req.followers_growth_fb, req.followers_growth_ig, req.followers_growth_threads,
        )
        from ai_reporter import normalise_terms
        outline = normalise_terms(result.get("outline", ""))
        slides = result.get("slides")

        # The scheduling gaps are inserted verbatim rather than left to the LLM.
        # Asked to summarise them it dropped two of three and inverted the third
        # ("週日互動率最低" when 週日 has no posts at all), and this section goes
        # to the ops team.
        # Same reason as the gaps below: the model kept omitting this section
        # entirely, and it is the one the ops team asked for.
        # Gross follows/unfollows are inserted verbatim: asked to write them the
        # model twice back-solved them from the follower delta and invented the
        # split (新增 0／退追 55, then 新增 100／退追 155).
        try:
            from follower_insights import acquisition_summary as _acq
            _a = _acq(req.brand_name, req.start_date, req.end_date) if req.end_date else ""
            if _a and outline:
                nl = chr(10)
                body = [l.strip() for l in _a.split("【各專案")[0].split(nl) if l.strip()]
                blk = ("二之一、 追蹤增減拆解（Facebook 每日新增／退追，系統自動計算）" + nl
                       + nl.join("•	" + l for l in body) + nl * 2)
                mk = "三、 後續規劃"
                outline = (outline.replace(mk, blk + mk, 1) if mk in outline
                           else outline + nl * 2 + blk.rstrip())
        except Exception as e:
            print(f"acquisition block failed: {e}")

        # Third section the model keeps dropping; insert it rather than ask.
        try:
            from geo_audit_summary import load as _gl, summarise as _gs
            _r, _q = _gl()
            if _r and outline:
                nl = chr(10)
                body = [l.strip() for l in _gs(_r, _q).split(nl)[1:] if l.strip()]
                blk = ("二之二、 GEO AI 答案巡檢（人工巡檢，無痕未登入）" + nl
                       + nl.join("•\t" + l for l in body) + nl * 2)
                mk = "三、 後續規劃"
                outline = (outline.replace(mk, blk + mk, 1) if mk in outline
                           else outline + nl * 2 + blk.rstrip())
        except Exception as e:
            print(f"geo block failed: {e}")

        try:
            from fb_api import baseline_summary as _bls
            bl_txt = _bls(req.brand_name, req.start_date, req.end_date) if req.end_date else ""
            # The guard used to be `"行事曆" not in outline`, meant to avoid a
            # duplicate section if the model wrote one itself. But 行事曆 is an
            # ordinary word: in W51 the notes said「行事曆導入以來最高」, the
            # model echoed it, and the whole 二之三 block was dropped silently.
            # Match the heading, not a word that can appear in running text.
            if bl_txt and outline and "二之三、" not in outline:
                body = [l.strip() for l in bl_txt.split("\n")[1:] if l.strip()]
                block = ("二之三、 行事曆／GEO 導入後對照（依凍結基準自動計算）\n"
                         + "\n".join(f"•\t{l}" for l in body) + "\n\n")
                marker = "三、 後續規劃"
                outline = (outline.replace(marker, block + marker, 1)
                           if marker in outline else outline + "\n\n" + block.rstrip())
        except Exception as bl_err:
            print(f"baseline block failed: {bl_err}")

        try:
            from fb_api import scheduling_gap_lines
            gaps = scheduling_gap_lines(req.brand_name, req.end_date) if req.end_date else []
            if gaps and outline:
                block = ("二之四、 排程觀察（依長期數據自動計算）\n"
                         + "\n".join(f"•\t{g}" for g in gaps)
                         + "\n\n")
                marker = "三、 後續規劃"
                outline = (outline.replace(marker, block + marker, 1)
                           if marker in outline else outline + "\n\n" + block.rstrip())
        except Exception as gap_err:
            print(f"scheduling gap block failed: {gap_err}")

        # 限動 goes in verbatim too. Its 瀏覽者／瀏覽次數 ratio is ~0.93 against
        # ~0.65 for a Feed photo, so the model must not be left free to average
        # the two or fold story views into the post totals.
        # Inserted after 二之四 so the sections come out in numeric order: each
        # block inserts itself directly above 三、後續規劃, so the last one in
        # wins the position closest to it.
        try:
            from fb_api import story_summary as _story
            st = _story(req.brand_name, req.start_date, req.end_date) if req.end_date else ""
            if st and outline:
                body = [l.strip() for l in st.split("\n")[1:] if l.strip()]
                block = ("二之五、 限時動態成效（Facebook，系統自動計算）\n"
                         + "\n".join(f"•\t{l}" for l in body) + "\n\n")
                marker = "三、 後續規劃"
                outline = (outline.replace(marker, block + marker, 1)
                           if marker in outline else outline + "\n\n" + block.rstrip())
        except Exception as st_err:
            print(f"story block failed: {st_err}")

        # Persist for next time — but only if the outline is clean text.
        # Avoid caching outlines that look like raw JSON / parse failures.
        from ai_reporter import _looks_like_raw_json
        if (req.start_date and req.end_date and outline
                and not result.get("error")
                and not _looks_like_raw_json(outline)):
            try:
                save_report(req.brand_name, req.start_date, req.end_date, outline, slides, req.notes)
            except Exception as save_err:
                print(f"reports cache save failed: {save_err}")

        return {
            "status": "success",
            "report": outline,
            "slides": slides,
            "from_cache": False,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class PptRequest(BaseModel):
    brand_name: str
    week_range: str
    slides: dict | None = None


@app.post("/api/generate-ppt")
def api_generate_ppt(req: PptRequest):
    try:
        from ppt_generator import build_ppt, _pretty_week
        data = build_ppt(req.brand_name, req.week_range, req.slides or {})
        filename = f"{req.brand_name}_{_pretty_week(req.week_range)}_週報.pptx"
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------------- 小號分頁
ALT_TAG = "小號"


@app.get("/api/alts")
def get_alt_accounts(days: int = 30):
    """Daily follower history for the Threads side accounts.

    Kept apart from /api/targets because these are tracked for their own sake
    and should not land in the brand totals.
    """
    targets = [t for t in supabase.table("targets").select("*").execute().data
               if ALT_TAG in (t.get("tags") or "")]
    if not targets:
        return {"accounts": [], "dates": []}

    tids = [t["id"] for t in targets]
    records = supabase.table("records").select("*").in_("target_id", tids) \
        .order("scraped_at").execute().data

    def taipei_day(ts: str) -> str:
        # stored as UTC; the scrape runs 08:00 Taipei, so the date must be
        # shifted or every morning's row lands on the previous day
        return (datetime.fromisoformat(ts.replace("Z", "+00:00"))
                + timedelta(hours=8)).strftime("%Y-%m-%d")

    # last reading of each day wins — the job can run more than once
    by_target: dict[int, dict[str, int]] = {tid: {} for tid in tids}
    for r in records:
        by_target[r["target_id"]][taipei_day(r["scraped_at"])] = r["followers"]

    # 最近瀏覽次數 shows on the profile only to a logged-in viewer, so the
    # logged-out scrape cannot see it; it is filled in by set_alt_views.py.
    views_store = {}
    views_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "data", "alt_views.json")
    if os.path.exists(views_path):
        try:
            with open(views_path, encoding="utf-8") as f:
                views_store = json.load(f)
        except Exception:
            views_store = {}

    # 讚／留言／轉發／分享 per post per day, written by auto_scrape_all.py
    posts_store = {"meta": {}, "daily": {}}
    posts_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "data", "alt_posts.json")
    if os.path.exists(posts_path):
        try:
            with open(posts_path, encoding="utf-8") as f:
                posts_store = json.load(f)
        except Exception:
            pass
    posts_daily = posts_store.get("daily", {})
    posts_meta = posts_store.get("meta", {})

    all_days = sorted({d for series in by_target.values() for d in series}
                      | {d for rows in views_store.values() for d in rows}
                      | {d for rows in posts_daily.values() for d in rows})[-days:]

    accounts = []
    for t in sorted(targets, key=lambda x: x["id"]):
        series = by_target[t["id"]]
        handle = (t["url"] or "").rstrip("/").split("@")[-1]
        vseries = views_store.get(handle, {})
        pseries = posts_daily.get(handle, {})

        def day_stats(d):
            """Totals for one day, plus the shares that are new since the last
            snapshot. A plain day-on-day difference of the totals would read
            as a loss the morning an old post stops being rendered, so count
            each post against its own previous reading instead."""
            rows = pseries.get(d)
            if not rows:
                return None
            earlier = [x for x in sorted(pseries) if x < d]
            before = pseries.get(earlier[-1], {}) if earlier else {}
            t = {"likes": 0, "comments": 0, "reposts": 0, "shares": 0,
                 "posts": len(rows), "new_shares": 0}
            for code, (lk, cm, rp, sh) in rows.items():
                t["likes"] += lk; t["comments"] += cm
                t["reposts"] += rp; t["shares"] += sh
                was = before.get(code)
                # a post seen for the first time contributes all of its shares
                t["new_shares"] += sh - (was[3] if was else 0) if before else 0
            return t

        points = [{"date": d, "followers": series.get(d),
                   "views": vseries.get(d), "posts": day_stats(d)}
                  for d in all_days]
        known = [p for p in points if p["followers"] is not None]
        latest = known[-1]["followers"] if known else None
        prev = known[-2]["followers"] if len(known) > 1 else None
        first7 = next((p["followers"] for p in known[-8:]), None)
        vknown = [p for p in points if p["views"] is not None]
        pknown = [p for p in points if p["posts"] is not None]
        latest_posts = pknown[-1]["posts"] if pknown else None

        top = []
        if pknown:
            rows = pseries[pknown[-1]["date"]]
            for code, (lk, cm, rp, sh) in sorted(rows.items(),
                                                 key=lambda kv: -kv[1][3])[:5]:
                if sh <= 0:
                    break
                meta = posts_meta.get(handle, {}).get(code, {})
                top.append({"code": code, "shares": sh, "likes": lk,
                            "comments": cm, "reposts": rp,
                            "url": meta.get("url"),
                            "excerpt": meta.get("excerpt", ""),
                            "first_seen": meta.get("first_seen")})

        accounts.append({
            "id": t["id"],
            "name": (t["name"] or "").replace("小號_", ""),
            "handle": handle,
            "views": vknown[-1]["views"] if vknown else None,
            "views_date": vknown[-1]["date"] if vknown else None,
            "views_change": (vknown[-1]["views"] - vknown[-2]["views"]
                             if len(vknown) > 1 else None),
            "url": t["url"],
            "followers": latest,
            "change_1d": None if latest is None or prev is None else latest - prev,
            "change_7d": None if latest is None or first7 is None or len(known) < 2
                         else latest - first7,
            "days_tracked": len(known),
            "shares": latest_posts["shares"] if latest_posts else None,
            "new_shares": latest_posts["new_shares"] if latest_posts else None,
            "likes": latest_posts["likes"] if latest_posts else None,
            "comments": latest_posts["comments"] if latest_posts else None,
            "post_count": latest_posts["posts"] if latest_posts else None,
            "posts_date": pknown[-1]["date"] if pknown else None,
            "top_posts": top,
            "series": points,
        })

    return {"accounts": accounts, "dates": all_days}
