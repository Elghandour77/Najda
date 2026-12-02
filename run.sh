#!/usr/bin/env bash
# One command: backend on :8000 + dashboard on :5173.  Usage: ./run.sh
set -e
cd "$(dirname "$0")"
[ -f .env ] && set -a && . ./.env && set +a
python3 -m pip install -q -r backend/requirements.txt
(cd dashboard && [ -d node_modules ] || npm install)
(cd backend && python3 -m uvicorn najda.server:app --host 0.0.0.0 --port 8000) &
API=$!
trap "kill $API" EXIT
sleep 2
echo ""
echo "  Dashboard:  http://localhost:5173"
echo "  Phones:     ws://$(hostname -I 2>/dev/null | awk '{print $1}'):8000  (vehicle id phone-1 / phone-2)"
echo ""
cd dashboard && npx vite --host
