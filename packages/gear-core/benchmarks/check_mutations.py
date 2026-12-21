"""Compile one deliberate semantic change at a time outside the checkout."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

CORE = Path(__file__).resolve().parents[1]
SUITE = CORE.parents[1] / "scripts" / "forever-auction"
CASES = (
    ("forever.rs", "scrolls[k] = count - owned;", "scrolls[k] = count;",
     "test_rust_payments.PaymentTests.test_all_enchant_combinations_after_price_and_supply_changes"),
    ("forever.rs", "goods[pos].1 += count;", "goods[pos].1 = count;",
     "test_rust_payments.PaymentTests.test_all_enchant_combinations_after_price_and_supply_changes"),
    ("forever.rs", "upgrades.saturating_sub(spare)", "upgrades",
     "test_rust_payments.PaymentTests.test_all_enchant_combinations_after_price_and_supply_changes"),
    ("forever.rs", "if total > self.budget {", "if total >= self.budget {",
     "test_retail_features.Parity.test_enhancements_on_owned_and_bought_gear_share_stock_and_budget"),
    ("forever.rs", "if g[15] != 0 &&", "if false &&",
     "test_gear_core.KernelTests.test_exact_windows_against_unpruned_cartesian_product"),
    ("auction.rs", "if quantity >= 2 {", "if quantity >= 3 {",
     "test_rust_market.MarketTests.test_exact_costs_and_ids_with_duplicates_and_ties"),
    ("curves.rs", "slope < 0.75 * p", "slope < 0.01 * p",
     "test_rust_calibration.Calibration.test_curves_generate_identical_requests_and_confirmations"),
    ("fights.rs", "gain <= 1.96 * error", "gain <= 0. * error",
     "test_rust_fights.Fights.test_paired_confidence_dual_winners_and_ties"),
    ("fights.rs", "let value = if cost > 0.", "let value = if cost > 9.",
     "test_rust_fights.Fights.test_paired_confidence_dual_winners_and_ties"),
    ("equipment.rs", "4 if !two => 0..0", "4 if !two => 14..15",
     "test_rust_domains.Domains.test_all_class_rules_both_hands_faction_and_professions"),
)


def main():
    survived = []
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for file in (*CORE.glob("*.rs"), CORE/"Cargo.lock", CORE/"Cargo.toml"):
            shutil.copyfile(file, root/file.name)
        env = dict(os.environ, CARGO_TARGET_DIR=str(root/"target"),
                   GILDRA_GEAR_LIBRARY=str(root/"target"/"debug"/"libgear.so"),
                   PYTHONDONTWRITEBYTECODE="1")

        def build():
            subprocess.run(["cargo","build","--locked","--quiet"], cwd=root, env=env, check=True)

        def run(*tests):
            return subprocess.run([sys.executable,"-m","unittest","-q",*tests], cwd=SUITE,
                                  env=env, text=True, capture_output=True)

        build()
        clean = run(*dict.fromkeys(case[3] for case in CASES))
        if clean.returncode or "skipped" in clean.stderr:
            raise RuntimeError(f"Clean control failed: {clean.stderr}")
        for filename, before, after, test in CASES:
            source = root/filename
            original = source.read_text()
            if before not in original:
                raise RuntimeError(f"Stale mutation in {filename}: {before}")
            source.write_text(original.replace(before,after))
            build()
            result = run(test)
            source.write_text(original)
            if result.returncode != 1 or "FAIL:" not in result.stderr or "ERROR:" in result.stderr:
                print(result.stderr[-600:],file=sys.stderr)
                survived.append((filename,before))
            else:
                print(f"Detected {filename} {after}",flush=True)
        if survived:
            raise RuntimeError(f"Surviving mutations or test errors: {survived}")


if __name__ == "__main__":
    main()
