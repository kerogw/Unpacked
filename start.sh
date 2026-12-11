#!/bin/sh
# Start Unpacked. It opens in your web browser and runs only on this computer.
#   macOS: double-click start.command (the first time: right-click it, choose Open, then Open again)
#   Linux: ./start.sh            or   ./start.sh /path/to/package.zip   to import that package first
cd "$(dirname "$0")" || exit 1
for py in python3 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    if [ -n "$1" ]; then
      "$py" -X utf8 -m app.ingest "$1" --force || exit 1
    fi
    exec "$py" -X utf8 -m app.server
  fi
done
echo
echo "  Unpacked needs Python 3.10 or newer, and it was not found."
echo "  Install it from https://www.python.org/downloads/ and start Unpacked again."
echo
if [ -t 0 ]; then printf "  Press Enter to close. "; read -r _; fi
exit 1
