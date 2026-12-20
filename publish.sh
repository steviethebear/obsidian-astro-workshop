#!/bin/zsh
# publish.sh: sync notes from your Obsidian vault, build Astro, commit, and push to GitHub.
set -e
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
cd "${0:A:h}"
/usr/bin/python3 sync_from_vault.py
npm run build
git add -A
if git diff --cached --quiet; then echo "no changes to publish"; exit 0; fi
git commit -q -m "${1:-publish: site update $(date '+%Y-%m-%d %H:%M')}"
if git remote get-url origin >/dev/null 2>&1; then
  git push -q origin main && echo "pushed; Cloudflare will deploy"
else
  echo "committed locally (no remote configured yet)"
fi
