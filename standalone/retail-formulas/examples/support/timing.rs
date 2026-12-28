use retail_formulas::fury::rotation::hybrid::{Horizon, SlayerTiming};

/// Explicit clock contrasts. No flags preserves the published continuous
/// estimates. The response preset uses fixed nominal delays, not jitter.
pub fn apply(models: &mut [Horizon], name: Option<&str>) {
    let Some(name) = name else { return };
    let mut t = SlayerTiming::default();
    match name {
        "ms" => t.whole_ms = true,
        "queue" => t.queue_ms = 250,
        "ms-queue" => {
            t.whole_ms = true;
            t.queue_ms = 250;
        }
        "async" => t = SlayerTiming::M70,
        "response" | "berserk" => {
            t = SlayerTiming {
                berserk_ms: if name == "response" {
                    0
                } else {
                    SlayerTiming::M70.berserk_ms
                },
                executioner_ms: 0,
                frenzy_ms: 0,
                ..SlayerTiming::M70
            }
        }
        _ => panic!("expected ms, queue, ms-queue, response, berserk or async"),
    }
    for m in models {
        m.set_slayer_timing(t).unwrap();
    }
}
