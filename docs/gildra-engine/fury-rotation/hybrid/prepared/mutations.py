from mutate import mutate

mutate(
    "prepared",
    ["snapshot", "catalog", "dbc", "levels", "intake", "prepared"],
    [
        ("realm", "self.realm\n", "self.realm + 1\n"),
        ("captured_budget", "self.budget\n", "self.budget + 1\n"),
        (
            "discard_last",
            "audit.reasons.into_iter().collect()",
            "audit.reasons.into_iter().take(1).collect()",
        ),
        (
            "distinct_inputs",
            "distinct_inputs: self.distinct_inputs",
            "distinct_inputs: self.distinct_inputs + 1",
        ),
        ("receipt", "receipt.region.capacity()", "receipt.region.len()"),
        (
            "source_slots",
            "self.receipt.sources.capacity()",
            "self.receipt.sources.len()",
        ),
        ("payload", "size_of_val(&*self.reasons)", "0"),
        ("reserve", "rows.len() + 1", "rows.len()"),
        (
            "drop_offer",
            "slot.extend_from_slice(rows)",
            "slot.extend_from_slice(&rows[..rows.len().saturating_sub(1)])",
        ),
        (
            "replace_worker_count",
            "self.budget, workers)\n    }\n\n    /// Diagnostics",
            "self.budget, 1)\n    }\n\n    /// Diagnostics",
        ),
        (
            "short_cap",
            "plate::streamed(actor, self.offers(), self.budget",
            "plate::streamed(actor, self.offers(), u64::MAX",
        ),
        (
            "full_cap",
            "plate::exhaustive(actor, self.offers(), self.budget",
            "plate::exhaustive(actor, self.offers(), 0",
        ),
        ("missing_control", "plate::exhaustive(actor,", "plate::streamed(actor,"),
    ],
    2,
    "raw_",
)
