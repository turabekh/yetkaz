#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../.."
cmp docs/design/tokens.css frontend/src/css/tokens.css
