"""Measure and verify the five pinned captures, from standalone/retail-market."""

import csv
import gzip
import json
import sys
from hashlib import sha256
from pathlib import Path

fixtures = Path("../../apps/web/tests/auction/completion/fixtures")
pins = json.loads(Path("captures.json").read_text())
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(("capture", "file", "source_bytes", "decoded_bytes", "auction_rows"))
rows = realms = 0
for capture, (manifest, classes, requirements) in sorted(pins.items()):
    root = fixtures / capture
    header = (root / "manifest.json").read_bytes()
    assert len(header) <= 4096 and sha256(header).hexdigest() == manifest
    out.writerow((capture, "manifest.json", len(header), len(header), ""))
    for stem, digest in [("classes", classes), ("requirements", requirements)]:
        path = root / f"{stem}.json.gz"
        data = path.read_bytes()
        assert len(data) <= 131072 and sha256(data).hexdigest() == digest
        size = len(gzip.decompress(data))
        assert size <= 2097152
        out.writerow((capture, path.name, len(data), size, ""))
    for entry in json.loads(header)["files"]:
        if entry["id"] is None:
            continue
        path = root / f"{entry['id']}.json.gz"
        data = path.read_bytes()
        assert len(data) <= 2097152
        raw = gzip.decompress(data)
        assert len(raw) <= 12582912 and sha256(raw).hexdigest() == entry["sha256"]
        count = entry["rows"]
        out.writerow((capture, path.name, len(data), len(raw), count))
        rows += count
        realms += 1
assert (len(pins), realms, rows) == (5, 14, 428022)
