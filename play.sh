#!/bin/bash
echo '========================================================='
echo 'Starting Erdos Invasion: The Ramsey Defense local server...'
echo '========================================================='
if [ -x "$(command -v open)" ]; then
  open http://localhost:8000
elif [ -x "$(command -v xdg-open)" ]; then
  xdg-open http://localhost:8000
fi
python3 -m http.server 8000
