#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
cd "$1"
cp "$here/raid_database_test.go" assets/database/
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$here/.." python3 - "$2" <<'PY'
import json
import sys
from variants import raid_items, raid_effects

items = raid_items() + raid_effects()["owned"] if sys.argv[1] == "raid" else json.loads(open("assets/database/raid-items.json").read())["items"]
with open("assets/database/expected-raid.json", "w") as f:
    json.dump({"items": items}, f)
PY
CGO_ENABLED=0 go test -tags=with_db -run '^TestRaidEquipment$' -count=1 -v ./assets/database
