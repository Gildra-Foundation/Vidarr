"""Inspect pinned source, package headers and two archived ELF files as data only."""

import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

REV = "18428cd3902412abc8ee274d19567d603e674e66"
BINARY = "8296b7d978824772d3c218d36038adc358403fb8df8103028395d29e1b815e8e"
BUILD_ID = "38a5427d558958c76d8cbc1e1a24992a3d3d4398"
PACKAGE = "12.2.0-14+deb12u1"
SOURCE = Path(__file__).resolve().parents[1] / "ancestral-sources" / "report.json"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def run(*args):
    return subprocess.check_output(args, env=dict(os.environ, LC_ALL="C")).decode()


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def sources(engine):
    old = json.loads(SOURCE.read_text())
    require(old["commit"] == REV, "M70 revision")
    current = {}
    for name in (
        "util/generic.hpp",
        "util/util.cpp",
        "util/rng.hpp",
        "player/player.cpp",
    ):
        source = run("git", "-C", engine, "show", f"{REV}:engine/{name}")
        require(
            hashlib.sha256(source.encode()).hexdigest() == old["engine_sha256"][name],
            name,
        )
        file = engine / name
        current[name] = digest(file)
        if name == "player/player.cpp":
            section = "\n".join(source.splitlines()[9351:9391])
            require(file.read_text().count(section) == 1, "local ancestral_call_t")
            for key in (
                "for ( auto id : spell_ids )",
                "stat_values.emplace_back",
                "util::stat_value(",
                "range::sort( stat_values,",
                "std::get<double>( a ) > std::get<double>( b )",
                "rng().range( 2 )",
            ):
                require(key in section, key)
        else:
            require(file.read_text() == source, name)
    spells = old["spells"][4:]
    require(
        [s["rating"] for s in spells] == ["crit", "haste", "mastery", "versatility"],
        "ratings",
    )
    require(
        old["spells"][3]["cooldown_ms"] == 120_000
        and all(s["duration_ms"] == 15_000 for s in spells),
        "no overlap",
    )
    dep = engine / "player/player.d"
    require(
        "util/generic.hpp" in dep.read_text().split("\n\n")[0], "wrapper dependency"
    )
    current["player/player.d"] = digest(dep)
    return current, [s["id"] for s in spells]


def toolchain():
    packages = ("g++-12", "libstdc++-12-dev:amd64", "libstdc++6:amd64")
    versions = {p: run("dpkg-query", "-W", "-f=${Version}", p) for p in packages}
    require(set(versions.values()) == {PACKAGE}, "Debian package versions")
    headers = Path("/usr/include/c++/12")
    anchors = {
        "algorithm": {61: "#include <bits/stl_algo.h>"},
        "bits/predefined_ops.h": {
            158: "_M_comp(*__it1, *__it2)",
            240: "_M_comp(__val, *__it)",
        },
        "bits/stl_algo.h": {
            1789: "__comp(__val, __next)",
            1809: "__comp(__i, __first)",
            1838: "_S_threshold = 16",
            1847: "__last - __first > int(_S_threshold)",
            1854: "std::__insertion_sort(__first, __last, __comp)",
            1912: "while (__last - __first > int(_S_threshold))",
            1937: "std::__introsort_loop(",
            1940: "std::__final_insertion_sort(",
            4853: "std::__sort(__first, __last, __gnu_cxx::__ops::__iter_comp_iter(__comp))",
        },
    }
    hashes = {}
    for name, limits in anchors.items():
        path = headers / name
        lines = path.read_text().splitlines()
        for number, text in limits.items():
            require(text in lines[number - 1], (name, number))
        hashes[name] = digest(path)
    return versions, hashes


def metadata(path, ids):
    comment = run("readelf", "-p", ".comment", path)
    require(f"GCC: (Debian {PACKAGE}) 12.2.0" in comment, "compiler")
    lines = [
        line
        for line in run("readelf", "-WsC", path).splitlines()
        if "ancestral_call_t" in line
    ]
    symbols = {}
    for name in ("__insertion_sort", "__introsort_loop", "execute", "spell_ids"):
        part = f"std::{name}<" if name.startswith("_") else f"ancestral_call_t::{name}"
        found = [
            line.split(maxsplit=7)
            for line in lines
            if part in line and (name != "execute" or line.endswith("::execute()"))
        ]
        require(len(found) == 1, name)
        _, address, size, kind, _, _, index, symbol = found[0]
        if name.startswith("_"):
            require(
                "ancestral_call_t::execute()::{lambda" in symbol, "wrong comparator"
            )
        require(kind == ("OBJECT" if name == "spell_ids" else "FUNC"), name)
        symbols[name] = {"address": hex(int(address, 16)), "size": int(size)}
        if name == "spell_ids":
            array_index = index
    # Decode the four actual unsigned IDs from this ELF's symbol and section.
    rodata = re.search(
        rf"\[\s*{array_index}\]\s+\.rodata\s+PROGBITS\s+(\w+)\s+(\w+)\s+(\w+)",
        run("readelf", "-WS", path),
    )
    require(rodata and symbols["spell_ids"]["size"] == 16, "spell_ids section")
    base, offset, length = (int(v, 16) for v in rodata.groups())
    position = int(symbols["spell_ids"]["address"], 16) - base
    require(0 <= position <= length - 16, "spell_ids bounds")
    with path.open("rb") as stream:
        stream.seek(offset + position)
        require(list(struct.unpack("<4I", stream.read(16))) == ids, "spell_ids order")
    return symbols


def branches(path, symbols):
    # Confirm the relevant comparisons even if build flags were not archived.
    # Addresses, operands and target symbols are local to the pinned ELF.
    intro = int(symbols["__introsort_loop"]["address"], 16)
    insert = int(symbols["__insertion_sort"]["address"], 16)
    end = int(symbols["execute"]["address"], 16) + symbols["execute"]["size"]
    listing = run(
        "objdump",
        "-d",
        "--no-show-raw-insn",
        "-M",
        "intel",
        f"--start-address={insert}",
        f"--stop-address={end}",
        path,
    )
    actual = {}
    for line in listing.splitlines():
        match = re.fullmatch(r"\s*([0-9a-f]+):\s*(.+)", line)
        if match:
            actual[match[1]] = " ".join(match[2].split(" <")[0].split())
    expected = {
        "216c9f7": "add rbx,0x18",
        "216c9fb": "call 2523ed0",
        "216ca00": "movsd QWORD PTR [rbx-0x18],xmm0",
        "216ca34": "sub rbx,r13",
        "216ca4c": f"call {intro:x}",
        "216c686": "sub rax,rdi",
        "216c689": "cmp rax,0x180",
        "216c68f": "jle 216c9b4",
        "216c9b4": "ret",
        "216ca51": "cmp rbx,0x180",
        "216ca58": "jle 216cbb8",
        "216cbbe": f"call {insert:x}",
        "216742f": "comisd xmm1,QWORD PTR [rdi]",
        "2167437": "jbe 2167490",
        "2167499": "comisd xmm1,xmm0",
        "216749d": "jbe 21674c5",
        "21674bf": "comisd xmm1,xmm0",
        "21674c3": "ja 21674a0",
    }
    for address, instruction in expected.items():
        require(actual.get(address) == instruction, (address, instruction))
    return list(expected)


def main(root):
    engine = root / "engine"
    binary = engine / "simc"
    obj = engine / "player/player.o"
    require(digest(binary) == BINARY, "unrecognized archive")
    require(BUILD_ID in run("readelf", "-n", binary), "build-id")
    require("libstdc++.so.6" in run("readelf", "-d", binary), "libstdc++")
    source, ids = sources(engine)
    versions, headers = toolchain()
    linked = metadata(binary, ids)
    local = metadata(obj, ids)
    require(all(linked[n]["size"] == local[n]["size"] for n in linked), "symbol sizes")
    print(
        json.dumps(
            dict(
                commit=REV,
                local_source_sha256=source,
                compiler_packages=versions,
                headers_sha256=headers,
                build_id=BUILD_ID,
                elf_sha256=BINARY,
                player_o_sha256=digest(obj),
                spell_ids=ids,
                elf_symbols=linked,
                player_o_symbols=local,
                verified_addresses=branches(binary, linked),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
