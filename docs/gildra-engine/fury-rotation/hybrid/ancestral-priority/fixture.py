"""Re-use the Orc and Troll benchmark with different races and matching controls."""

from pathlib import Path
import sys

source = Path(__file__).resolve().parents[1] / "racial-priority"
destination = Path(sys.argv[1]).resolve()
destination.mkdir(exist_ok=True)
for filename in ("bench.rs", "measure.py", "order.py"):
    text = (source / filename).read_text()
    if filename == "bench.rs":
        # Convert the two Pandaren strength offsets. Keep include paths valid
        # when the generated source lives outside the repository.
        text = text.replace(
            '"orc_base" => ("pandaren", 3.)', '"orc_base" => ("pandaren", 2.)'
        )
        text = text.replace(
            '"troll_base" => ("pandaren", 1.)', '"troll_base" => ("pandaren", 3.)'
        )
        text = text.replace('include_str!("..', f'include_str!("{source}/..')
        controls = Path(__file__).with_name("controls.rs").resolve()
        text = text.replace(
            "fn main() {", f'#[path = "{controls}"] mod controls;\nfn main() {{'
        )
        sep = "        let scores = match model.as_str()"
        text = text.replace(
            sep,
            '        if model == "controls" { controls::write(control, branch, &rows); continue; }\n'
            + sep,
        )
        text = text.replace(
            'println!("control\\tbranch\\trow\\tscore");',
            'if model == "controls" { println!("control\\tbranch\\trow\\ta\\tb\\tstatic_iron\\tenrage_iron\\tstatic_a\\tenrage_a\\tstatic_b\\tenrage_b"); } else { println!("control\\tbranch\\trow\\tscore"); }',
        )
    for original, new in (("orc", "dark_iron_dwarf"), ("troll", "maghar_orc")):
        text = text.replace(f'"{original}"', f'"{new}"').replace(
            f'"{original}_base"', f'"{new}_base"'
        )
    (destination / filename).write_text(text)
