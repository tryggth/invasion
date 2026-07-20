@echo off
echo =========================================================
echo Starting Erdos Invasion: The Ramsey Defense local server...
echo =========================================================
start http://localhost:8000
python -m http.server 8000
