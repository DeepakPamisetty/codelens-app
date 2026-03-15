#!/usr/bin/env bash
# ─────────────────────────────────────────────────────
#  CodeLens — Start Script
#  Just run:  ./start.sh
# ─────────────────────────────────────────────────────
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR/backend"

# ── Check API key ─────────────────────────────────────
if ! grep -qE "^ANTHROPIC_API_KEY=sk-ant" .env 2>/dev/null; then
  echo ""
  echo "  ┌──────────────────────────────────────────────────┐"
  echo "  │  One-time setup required                         │"
  echo "  │                                                  │"
  echo "  │  Open  backend/.env  and set your key:           │"
  echo "  │  ANTHROPIC_API_KEY=sk-ant-your-key-here          │"
  echo "  │                                                  │"
  echo "  │  Get a free key → console.anthropic.com          │"
  echo "  └──────────────────────────────────────────────────┘"
  echo ""
  exit 1
fi

# ── Install dependencies ──────────────────────────────
echo "→ Checking dependencies..."
pip install -r requirements.txt -q --break-system-packages 2>/dev/null \
  || pip install -r requirements.txt -q

# ── Open browser after short delay ───────────────────
(
  sleep 2
  URL="http://localhost:8000"
  if command -v xdg-open &>/dev/null; then
    xdg-open "$URL"           # Linux
  elif command -v open &>/dev/null; then
    open "$URL"               # macOS
  elif command -v start &>/dev/null; then
    start "$URL"              # Windows Git Bash
  fi
) &

# ── Start server ──────────────────────────────────────
echo ""
echo "  ╔══════════════════════════════════════════╗"
echo "  ║  CodeLens v3  — ready                    ║"
echo "  ║                                          ║"
echo "  ║  Open → http://localhost:8000            ║"
echo "  ║                                          ║"
echo "  ║  Users need NO API key.                  ║"
echo "  ║  Press Ctrl+C to stop.                   ║"
echo "  ╚══════════════════════════════════════════╝"
echo ""

python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
