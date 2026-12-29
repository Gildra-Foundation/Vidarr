"""Run the current tree-pin guards in a disposable copy of retail-formulas."""

import mutate_fury
from verify_fury_reports import BOUND_PIN, PIN_FILTERS

if __name__ == "__main__":
    mutate_fury.SUITES["pin"] = PIN_FILTERS, BOUND_PIN
    raise SystemExit(mutate_fury.main())
