#!/usr/bin/env bash
# Start Relate Doctor's web app inside a GitHub Codespace.
cd "$(dirname "$0")/.." || exit 1
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c "import relate" 2>/dev/null; then
  echo "Installing Relate Doctor (first start only)..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || exit 1
fi
echo
echo "============================================================"
echo " Relate Doctor is starting."
echo " A browser tab opens by itself. If it does not:"
echo "   open the PORTS tab below and click the globe icon on 8620,"
echo "   or Ctrl/Cmd+click the https://...app.github.dev link below."
echo "============================================================"
echo
exec .venv/bin/python -m relate_doctor ui
