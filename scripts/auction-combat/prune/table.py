"""Render bench() JSON lines. Each side gives wall and CPU in ms."""
import json
import sys


def fmt(values):
    return "%.4g [%.4g, %.4g]" % tuple(values)


if __name__ == "__main__":
    print("| Case | Base → trial | Base wall | Trial wall | Base CPU | Trial CPU | KiB |")
    print("|---|---|---|---|---|---|---:|")
    for line in sys.stdin:
        if not line.startswith('{"label":'):
            continue
        row = json.loads(line)
        a, b = row["ms"]
        print("|", " | ".join([row["label"], " → ".join(map(str, row["results"])),
                               fmt(a[0]), fmt(b[0]), fmt(a[1]), fmt(b[1]), str(row["rss"])]), "|")
