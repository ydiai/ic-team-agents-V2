#!/usr/bin/env python3
"""把報告貼到 GitHub Issue（每天一張 Issue；晨間建立，傍晚以 comment 追加）。需要 gh CLI 與 GH_TOKEN。

用法：
  gh_post.py issue   --date 2026-12-15 --file reports/2026-12-15/01_manager_assignment.md
  gh_post.py comment --date 2026-12-15 --file reports/2026-12-15/20_manager_review.md --title "🔍 主管晚間審閱"
"""
import argparse
import json
import subprocess
import sys

LIMIT = 60000  # GitHub body/comment 上限 65536 字元


def gh(*a, inp=None):
    return subprocess.run(["gh", *a], input=inp, text=True, capture_output=True, check=True).stdout.strip()


def clip(text: str, link: str) -> str:
    if len(text) <= LIMIT:
        return text
    return text[:LIMIT] + f"\n\n…（內容過長已截斷，完整版：{link}）"


def find_issue(date: str):
    out = gh("issue", "list", "--state", "all", "--search", f"[Daily] {date} in:title", "--json", "number,title", "--limit", "5")
    for it in json.loads(out or "[]"):
        if date in it["title"]:
            return it["number"]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["issue", "comment"])
    ap.add_argument("--date", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    text = open(a.file, encoding="utf-8").read()
    repo = gh("repo", "view", "--json", "url", "-q", ".url")
    link = f"{repo}/blob/HEAD/{a.file}"
    if a.kind == "issue":
        subprocess.run(["gh", "label", "create", "daily", "--force", "--color", "0E8A16"], capture_output=True)
        if find_issue(a.date):
            print("issue exists, skip create")
            return
        gh("issue", "create", "--title", f"[Daily] {a.date} 設計處站會與派工", "--label", "daily",
           "--body", clip(text, link))
    else:
        n = find_issue(a.date)
        if n is None:  # 晨間沒跑成功：建立一張
            gh("issue", "create", "--title", f"[Daily] {a.date} 設計處站會與派工", "--label", "daily",
               "--body", f"（晨間派工未產出）\n\n{link}")
            n = find_issue(a.date)
        body = (f"## {a.title}\n\n" if a.title else "") + text
        gh("issue", "comment", str(n), "--body", clip(body, link))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        print(e.stderr, file=sys.stderr)
        sys.exit(1)
