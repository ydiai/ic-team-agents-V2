#!/usr/bin/env bash
# 一鍵部署：建立 GitHub repo、推送、設定 secret、啟用 Actions、手動觸發一次 dry-run。
# 需求：gh CLI 已登入（gh auth login）、git。
# 用法：GROQ_API_KEY=gsk_... ./scripts/deploy.sh <repo-name> [--public]
set -euo pipefail
REPO="${1:?用法: deploy.sh <repo-name> [--public]}"
VIS="--private"; [ "${2:-}" = "--public" ] && VIS="--public"
: "${GROQ_API_KEY:?請先 export GROQ_API_KEY}"

[ -d .git ] || git init -b main
git add -A && git commit -qm "init: MTK-style manager/engineer agents" || true
gh repo create "$REPO" $VIS --source=. --remote=origin --push
gh secret set GROQ_API_KEY --body "$GROQ_API_KEY"
# 允許 workflow 以 GITHUB_TOKEN 寫入（commit state、開 Issue）
OWNER_REPO="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
gh api -X PUT "repos/$OWNER_REPO/actions/permissions/workflow" -f default_workflow_permissions=write >/dev/null
echo "== dry-run（不花 API 費用）驗證管線 =="
gh workflow run morning-assign.yml -f mock=true -f force=true
sleep 5
echo "完成。到 Actions 頁面確認；正式排程：台北 09:00 派工、18:00 回報（週一~週五）。"
echo "第一次真實執行：gh workflow run morning-assign.yml -f force=true"
