#!/usr/bin/env bash
# Jalankan Web UI Podcast Clipper.
# Pemakaian:
#   ./run_webui.sh                 # buka di localhost:8501
#   ./run_webui.sh --network       # bisa diakses dari device lain di jaringan yang sama
set -e
cd "$(dirname "$0")"

PY=python3
command -v python3 >/dev/null 2>&1 || PY=python

if [ "$1" == "--network" ]; then
  "$PY" -m streamlit run webui/Main.py --server.address 0.0.0.0 --server.port 8501
else
  "$PY" -m streamlit run webui/Main.py --server.port 8501
fi
