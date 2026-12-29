//! Include just the production streaming reducer from this revision.
//! Compare the same error metric with a retained two-pass matrix.
mod fury {
    pub mod rotation {
        pub mod hybrid {
            use std::{collections::BTreeSet, hint::black_box};

            mod source;
            use source::Differences;

            type Row = [f64; 6];
            const TIME: f64 = 120.;

            fn row(i: usize) -> Row {
                let x = i as u64;
                let shared = (x.wrapping_mul(1442695040888963407) >> 32) as f64;
                std::array::from_fn(|j| {
                    let k = (j as u64 + 1).wrapping_mul(1103515245);
                    let noise = (x.wrapping_mul(k).rotate_left(21) >> 41) as f64;
                    1e12 + shared + noise
                })
            }

            pub fn run() {
                let mut args = std::env::args().skip(1);
                let mode = args.next().unwrap();
                let n = args.next().unwrap().parse::<usize>().unwrap();
                let mut edges = BTreeSet::new();
                Differences::plan(&[0, 1, 2, 3, 4, 5], &mut edges);
                assert_eq!(edges.len(), 15);
                if mode == "reduce" {
                    let mut stream = Differences::new(6, edges).unwrap();
                    for i in 0..n {
                        stream.observe(black_box(&row(i)));
                    }
                    for ((a, b), se) in stream.finish(n, TIME).unwrap() {
                        println!("{a},{b},{se:.16e}");
                    }
                } else {
                    assert_eq!(mode, "retain");
                    let rows = black_box((0..n).map(row).collect::<Vec<_>>());
                    for (a, b) in edges {
                        let mean = rows.iter().map(|r| r[a] - r[b]).sum::<f64>() / n as f64;
                        let sum = rows
                            .iter()
                            .map(|r| (r[a] - r[b] - mean).powi(2))
                            .sum::<f64>();
                        let se = (sum / (n * (n - 1)) as f64).sqrt() / TIME;
                        println!("{a},{b},{se:.16e}");
                    }
                }
            }
        }
    }
}

fn main() {
    fury::rotation::hybrid::run();
    let status = std::fs::read_to_string("/proc/self/status").unwrap();
    let peak = status
        .lines()
        .find(|line| line.starts_with("VmHWM:"))
        .unwrap();
    println!("{}", peak.split_whitespace().nth(1).unwrap());
}
