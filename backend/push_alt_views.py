# -*- coding: utf-8 -*-
"""Push the day's 最近瀏覽次數 so the deployed dashboard sees it.

Follower counts reach the live site through Supabase, but views live in
data/alt_views.json, which only this machine writes — the GitHub Actions
scrape has no Threads login and never fills it in. Without this step the
views column on the deployed site freezes at whatever was last committed.

Run after auto_scrape_all.py. Commits nothing but that one file, and says
so and stops rather than guessing if anything looks unexpected.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
TARGET = "backend/data/alt_views.json"
# The GitHub Action owns this one and rewrites it daily, so a local edit is
# only in the way of the rebase; our own copy is not worth a conflict.
THEIRS = "backend/data/follower_daily.json"


def git(*args, check=True):
    r = subprocess.run(["git", "-C", REPO, *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        print(f"  git {' '.join(args)} 失敗：{(r.stderr or r.stdout).strip()[:300]}")
        raise SystemExit(1)
    return r


def main() -> int:
    if not os.path.exists(os.path.join(HERE, "data", "alt_views.json")):
        print("沒有 alt_views.json，跳過。")
        return 0

    dirty = bool(git("diff", "--quiet", "--", TARGET, check=False).returncode)
    # A push that failed yesterday leaves the commit behind with a clean file,
    # so looking only at the working tree would strand it forever.
    pending = bool(git("log", "--oneline", "origin/main..HEAD", "--", TARGET,
                       check=False).stdout.strip())
    if not dirty and not pending:
        print("瀏覽數沒有變化，不用推。")
        return 0

    # drop our copy of the Action's file so the rebase below has a clean tree
    if dirty and git("diff", "--quiet", "--", THEIRS, check=False).returncode:
        git("checkout", "--", THEIRS)
        print(f"  已還原 {THEIRS}（由 GitHub Action 維護）")

    if dirty:
        # --only keeps anything else that happens to be staged out of this commit
        git("commit", "--only", TARGET, "-m", "Update Threads 最近瀏覽次數")
        print("  已 commit")
    else:
        print("  有上次沒推成功的 commit，直接補推")

    # Anything else left modified in the tree stops the rebase dead, and this
    # runs unattended at 08:00 — park it and put it back afterwards.
    stashed = False
    if git("diff", "--quiet", check=False).returncode:
        if git("stash", "push", "-m", "push_alt_views", check=False).returncode == 0:
            stashed = True
            print("  已暫存其他未提交的變更")

    r = git("pull", "--rebase", "origin", "main", check=False)
    if stashed:
        git("stash", "pop", check=False)
    if r.returncode != 0:
        print(f"  pull --rebase 失敗，沒有推送：{(r.stderr or r.stdout).strip()[:300]}")
        print("  本機的 commit 還在，排解衝突後再手動 push 即可。")
        return 1

    r = git("push", "origin", "HEAD:main", check=False)
    if r.returncode != 0:
        print(f"  push 失敗：{(r.stderr or r.stdout).strip()[:300]}")
        return 1

    print("  已推送，Vercel 與 Render 會自動重新部署。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
