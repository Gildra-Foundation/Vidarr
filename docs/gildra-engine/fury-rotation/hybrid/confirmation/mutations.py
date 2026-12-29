"""Verify the second worker grant on the original paired samples."""

import mutate_fury as m

m.SUITES["grant"] = (
    ("fury::rotation::hybrid::gear::tests::",),
    [
        (
            "retain_workers",
            m.GEAR,
            "workers,\n            ..self.config",
            "workers: self.config.workers,\n            ..self.config",
        ),
        (
            "fallback",
            m.GEAR,
            "workers,\n            ..self.config",
            "workers: 1,\n            ..self.config",
        ),
        (
            "invalid_fallback",
            m.GEAR,
            "if workers == 0 || groups <= self.groups()",
            "let workers=workers.max(1); if groups <= self.groups()",
        ),
        *(row for row in m.GEAR_MUTATIONS if row[0] in ("repeat_seed", "same_count")),
    ],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
