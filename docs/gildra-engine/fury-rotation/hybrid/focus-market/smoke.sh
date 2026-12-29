#!/usr/bin/env bash
# Run in standalone/retail-market with CLI and new output directory arguments.
set -euo pipefail
"$1" plate data ../../apps/web/tests/auction/completion/fixtures \
  ../fury-poc/hero.simc 4 2 56113 8 "$2" --focus-final --final-groups 64 \
  us-20261225-0018/3676/10000000 us-20261225/1151/0 \
  us-20261225/1151/12500000 eu-20261225-0622/1403/12500000
