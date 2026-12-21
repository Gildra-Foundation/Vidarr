"""Reproducibly package the read-only Forever exporter. Use --write to refresh the web download."""
import argparse
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo


def build(root):
    output=BytesIO()
    with ZipFile(output,"w") as archive:
        for name in ("WowArcanaForever.toc","Inventory.lua","Copy.lua","README.md"):
            entry=ZipInfo("WowArcanaForever/"+name)
            entry.external_attr=0o100644<<16
            archive.writestr(entry,(root/name).read_bytes())
    return output.getvalue()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true")
    root=Path(__file__).resolve().parents[2]
    data=build(root/"addons/WowArcanaForever")
    download=root/"apps/web/public/downloads/WowArcanaForever-1.0.0.zip"
    if parser.parse_args().write:
        download.parent.mkdir(parents=True,exist_ok=True)
        download.write_bytes(data)
    if download.read_bytes()!=data:
        raise ValueError("Rebuild the Forever addon download")
    print("PASS reproducible Forever addon download",len(data),"bytes")
