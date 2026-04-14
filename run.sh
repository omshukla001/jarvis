#!/bin/bash
set -e

echo ""
echo "   ██╗ █████╗ ██████╗ ██╗   ██╗██╗███████╗"
echo "   ██║██╔══██╗██╔══██╗██║   ██║██║██╔════╝"
echo "   ██║███████║██████╔╝██║   ██║██║███████╗"
echo "   ██║██╔══██║██╔══██╗╚██╗ ██╔╝██║╚════██║"
echo "   ██║██║  ██║██║  ██║ ╚████╔╝ ██║███████║"
echo "   ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝  ╚═══╝  ╚═╝╚══════╝"
echo ""

check() { command -v "$1" &>/dev/null || { echo "  ✗ $1 not found. $2"; exit 1; }; }
check claude  "npm install -g @anthropic-ai/claude-code && claude login"
check python3 "Install Python 3.10+"
check node    "Install Node.js 18+"

[ -z "$ANTHROPIC_API_KEY" ] && {
  echo "  ✗ ANTHROPIC_API_KEY not set."
  echo "    Run: export ANTHROPIC_API_KEY=sk-ant-..."
  exit 1
}

echo "  ✓ All checks passed"
mkdir -p ~/jarvis-workspace ~/jarvis-projects
cp jarvis-workspace/CLAUDE.md ~/jarvis-workspace/CLAUDE.md 2>/dev/null || true

echo "  → Setting up Python venv..."
python3 -m venv .venv 2>/dev/null || true
source .venv/bin/activate

echo "  → Installing Python deps..."
pip install -q -r backend/requirements.txt

echo "  → Installing frontend deps..."
cd frontend && npm install --silent

echo "  → Building React app..."
npm run build --silent && cd ..

echo ""
echo "  Starting Jarvis..."
echo "  ● Laptop: http://localhost:8000  (opens automatically)"
echo "  ● Phone:  scan QR in terminal below"
echo ""

source .venv/bin/activate
cd backend
uvicorn main:app --host 0.0.0.0 --port 8000
