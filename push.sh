#!/bin/bash
cd "$(dirname "$0")" || exit 1
fail() { echo "❌ Ruk gaya: $1. Upar ki lines chat mein paste karein (keys hata kar)."; exit 1; }
[ -d .git ] || git init -q
git check-ignore -q .env || echo ".env" >> .gitignore
git add . || fail "git add"
git diff --cached --quiet || git commit -qm "Ready for Vercel with automatic database" || fail "commit"
git branch -M main
URL=https://github.com/JASNEET-KAUR-2/twiggy-genie.git
git remote set-url origin $URL 2>/dev/null || git remote add origin $URL
git push -u origin main || fail "push"
echo "✅ GitHub par push ho gaya"
if [ -f .env ]; then grep -E "^(GEMINI|GROQ)_API_KEY=" .env | pbcopy; echo "✅ Keys copy ho gayi: Vercel ke Environment Variables mein Cmd+V"; fi
open "https://vercel.com/new"
