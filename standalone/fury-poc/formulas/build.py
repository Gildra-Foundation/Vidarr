"""Resolve data references before compiling. Never execute expressions from rules.txt."""

import ast, json, re
from pathlib import Path

base = Path(__file__).parent
records = {
    x["spell"]: x
    for x in map(json.loads, (base / "data.jsonl").read_text().splitlines())
}
effects = {(i, e["index"]): e for i, r in records.items() for e in r["effects"]}
meta = {
    "t": "Duration",
    "cap": "Stacks",
    "p": "Proc Chance",
    "rppm": "Real PPM",
    "icd": "Internal Cooldown",
    "cost": "Resource",
}
operators = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Mod: "%"}
functions = {
    "m": 1,
    "ge": 2,
    "lt": 2,
    "eq": 2,
    "aoe": 2,
    "round10": 1,
    "min": 2,
    "max": 2,
    "prd": 1,
}


def compile_expr(node, spell, rank, inputs):
    def emit(n):
        return compile_expr(n, spell, rank, inputs)

    if isinstance(node, ast.Constant):
        return str(float(node.value))
    if isinstance(node, ast.Name):
        if re.fullmatch("E[0-9]+", node.id):
            return str(effects[spell, int(node.id[1:])]["values"][rank - 1])
        inputs.add(node.id)
        return node.id
    if isinstance(node, ast.BinOp):
        return f"({emit(node.left)} {operators[type(node.op)]} {emit(node.right)})"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return f"(-{emit(node.operand)})"
    if not isinstance(node, ast.Call) or node.keywords:
        raise ValueError(ast.dump(node))
    f = node.func.id
    if f == "prd":
        return "const { prd_constant(" + emit(node.args[0]) + ") }"
    if f in functions:
        if len(node.args) != functions[f]:
            raise ValueError(f)
        return f + "(" + ", ".join(map(emit, node.args)) + ")"
    args = [a.value for a in node.args]
    i = args[0]
    if f in meta:
        s = records[i]["meta"][meta[f]]
        v = float(re.search(r"([\d.]+) maximum" if f == "cap" else r"^([\d.]+)", s)[1])
        return str(v / 100 if f == "p" else v)
    effect = effects[i, args[1] if len(args) > 1 else 1]
    if f in ("mh", "oh", "dot"):
        if (
            not effect["ap"]
            or effect["values"] != [0.0]
            or (f == "dot" and not effect["tick"])
        ):
            raise ValueError((spell, f, i))
        hand = "oh_power" if f == "oh" else "mh_power"
        inputs.add(hand)
        return f"({effect['ap']} * {hand})"
    if f in ("period", "sp"):
        value = effect["tick" if f == "period" else "sp"]
        if not value:
            raise ValueError((spell, f, i))
        return str(value)
    if f == "e" and len(effect["values"]) == 1:
        return str(effect["values"][0])
    raise ValueError((spell, f, i))


def casts():
    yield "pub fn base_cast(id:u32)->Option<Cast>{match id{"
    for i, r in records.items():
        fields = r["meta"]

        def seconds(k):
            return float(fields.get(k, "0").split()[0])

        charges = re.fullmatch(
            r"(\d+) \(([0-9.]+) seconds cooldown\)", fields.get("Charges", "")
        )
        count, recharge = (int(charges[1]), float(charges[2])) if charges else (0, 0.0)
        costs = list(
            map(
                float,
                re.findall(r"[0-9.]+", fields.get("Resource", "0").split(" Rage")[0]),
            )
        )
        if not (
            seconds("Cooldown")
            or seconds("GCD")
            or count
            or costs[0]
            or seconds("Category Cooldown")
        ):
            continue
        cd_haste = i in effects[137047, 1]["targets"]
        gcd_haste = i in effects[137047, 2]["targets"]
        charge_haste = r["category"] == 1672
        yield f"""{i}=>Some(Cast{{rage:({costs[0]},{costs[-1]}),charges:{count},gcd:{seconds("GCD")},cd:{seconds("Cooldown")},category_cd:{seconds("Category Cooldown")},recharge:{recharge},haste:({str(gcd_haste).lower()},{str(cd_haste).lower()},{str(charge_haste).lower()})}}),"""
    yield "_=>None,}}"


def fast_api(rules):
    """Emit the same resolved expressions without name lookups in the fight loop."""
    yield "#[allow(dead_code, unused_imports, unused_parens)] pub mod fast {"
    for i, rule in rules.items():
        name = re.sub(
            r"[^a-z0-9]+", "_", records[i]["name"].lower().replace("'", "")
        ).strip("_")
        yield f"pub mod {name}_{i} {{ use super::super::*;"
        for rank, row in enumerate(rule["rows"], 1):
            suffix = f"_r{rank}" if len(rule["rows"]) > 1 else ""
            for key, expr in row["out"].items():
                used = set(re.findall(r"\b[a-z_]+\b", expr))
                args = ", ".join(k + ":f64" for k in row["inputs"] if k in used)
                yield f"#[inline] pub fn {key}{suffix}({args})->f64 {{ {expr} }}"
        yield "}"
    yield "}"


def generate():
    rules = {}
    cases = []
    for line in (base / "rules.txt").read_text().splitlines():
        if line.startswith("#") or not line:
            continue
        key, event, formula = line.split("|")
        i = int(key)
        if i in rules:
            raise ValueError(i)
        expr = ast.parse("rule(" + formula + ")", mode="eval").body
        if (
            expr.args
            or not expr.keywords
            or len(set(k.arg for k in expr.keywords)) != len(expr.keywords)
        ):
            raise ValueError(line)
        rows = []
        for rank in range(1, records[i]["ranks"] + 1):
            inputs = set()
            out = {
                kw.arg: compile_expr(kw.value, i, rank, inputs) for kw in expr.keywords
            }
            name = f"{i}, {rank}"
            lines = [f"({name}) => {{"]
            for field in sorted(inputs):
                lines.append(f'let {field} = get("{field}")?;')
            lines += [
                "vec![" + ", ".join(f'("{k}", {v})' for k, v in out.items()) + "]",
                "}",
            ]
            cases.append("\n".join(lines))
            rows.append(dict(inputs=sorted(inputs), out=out))
        rules[i] = dict(event=event, formula=formula, rows=rows)
    missing = {i for i, r in records.items() if r["group"] != "Linked"} - rules.keys()
    if missing:
        raise ValueError(missing)
    info = ",\n".join(
        f'({i}, {rank}, &{json.dumps(row["inputs"])})'
        for i, rule in rules.items()
        for rank, row in enumerate(rule["rows"], 1)
    )
    code = "// Generated by build.py. Edit rules.txt instead.\n"
    code += "\n".join(fast_api(rules)) + "\n"
    code += "\n".join(casts()) + "\n"
    terms = {(i, j): e["ap"] for (i, j), e in effects.items() if e["ap"]}
    code += "pub fn ap_coefficient(id:u32,effect:u8)->Option<f64>{match (id,effect){\n"
    code += (
        "".join(f"({i},{j})=>Some({v}),\n" for (i, j), v in sorted(terms.items()))
        + "_=>None,}}\n"
    )
    code += f"pub const CASES: &[(u32,u8,&[&str])] = &[\n{info}\n];\n"
    code += (
        """#[allow(unused_parens)]
pub fn evaluate(id:u32,rank:u8,input:&[(&str,f64)])->Result<Vec<(&'static str,f64)>,Error>{
let get=|key| read(input,key);
let values=match (id,rank){
"""
        + "\n".join(cases)
        + """
_=>return Err(Error::UnknownRule),
};
if values.iter().any(|(_,v)| !v.is_finite()){return Err(Error::InvalidResult)}
Ok(values)
}
"""
    )
    (base / "generated.rs").write_text(code)
    print(len(rules), "rules,", len(cases), "rank cases")
    return rules


if __name__ == "__main__":
    generate()
