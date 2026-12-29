#!/usr/bin/env bash
# From standalone/retail-market. Pass an existing empty directory to rebuild.
set -euo pipefail
d=../../docs/gildra-engine/fury-rotation/hybrid
v=$d/focus-both
out=${1:-$v}
if [ "$#" -gt 0 ]; then
    bash "$d/focus-market/build.sh" "$out" cd03d3a2
    cli="$out/target/release/retail-market"
    bash "$d/focus-market/smoke.sh" "$cli" "$out/smoke"
    diff -ru "$v/smoke" "$out/smoke"
    python3 -B "$d/focus-queue/run.py" "$cli" "$out/queue"
    python3 -B "$d/focus-replay/record.py" "$cli" "$out/replay"
    python3 -B "$v/holdout.py" "$cli" "$out/holdout"
else
    sha256sum --quiet -c "$v/inputs.sha256"
    python3 -B "$d/focus-queue/test_audit.py"
    python3 -B "$v/test_rule.py"
fi
for name in queue replay holdout/67122902 holdout/67122903; do
    mode=queue
    if [[ $name == replay ]]; then mode=replay; fi
    check=(python3 -B "$v/verify.py" "$mode" "$out/$name")
    "${check[@]}" | diff -u "$v/$name.csv" -
    if [ "$#" -gt 0 ]; then
        "${check[@]}" summary
    else
        "${check[@]}" summary | diff -u "$v/$name.txt" -
    fi
done
