#!/bin/bash
set -euo pipefail
sed 's/market.py routed.py/market.py dual.py evolution.py/;s|/routed.py|/dual.py|' route_build.sh | bash
