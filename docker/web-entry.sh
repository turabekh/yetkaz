#!/bin/sh
if [ -f /web/package.json ]; then
  npm install --no-audit --no-fund || { echo "npm install failed; container stays up for debugging"; exec sleep infinity; }
  exec npm run dev
else
  echo "frontend not scaffolded yet; idling"
  exec sleep infinity
fi
