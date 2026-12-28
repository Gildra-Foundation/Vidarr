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
        "response" => {
            t = SlayerTiming {
                whole_ms: true,
                queue_ms: 250,
                lag_ms: 5,
                poll_ms: 100,
            }
        }
        _ => panic!("expected ms, queue, ms-queue or response"),
    }
    for m in models {
        m.set_slayer_timing(t).unwrap();
    }
}
