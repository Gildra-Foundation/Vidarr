//! Join exact static gem and enchant vectors. No combat scores or pruning.
use std::io::{self, Read, Write};

struct Row {
    cost: u32,
    strength: u32,
    ratings: [usize; 4],
    code: u32,
}

fn rows(input: &mut impl Iterator<Item = u32>, n: u32, bits: u32) -> Vec<Row> {
    (0..n)
        .map(|_| {
            let cost = input.next().unwrap();
            let strength = input.next().unwrap();
            let ratings = std::array::from_fn(|_| input.next().unwrap() as usize);
            let code = input.next().unwrap();
            assert!(code < 1 << bits && ratings.iter().sum::<usize>() <= 128);
            Row {
                cost,
                strength,
                ratings,
                code,
            }
        })
        .collect()
}

fn choose3(n: usize) -> usize {
    n * (n - 1) * n.saturating_sub(2) / 6
}

// For fixed strength and total secondary rating, index triples by their
// sum, then the last two components' sum, then the final component.
fn rank(h: usize, m: usize, v: usize) -> usize {
    choose3(h + m + v + 2) + (m + v) * (m + v + 1) / 2 + v
}

fn join(w: &mut impl Write, mut gems: Vec<Row>, enchants: &[Row], budget: u32) -> io::Result<()> {
    assert!(enchants.iter().all(|v| v.strength == 0));
    assert!(enchants.windows(2).all(|p| p[0].cost <= p[1].cost));
    gems.sort_unstable_by_key(|r| (r.strength, r.ratings.iter().sum::<usize>()));
    for group in gems.chunk_by(|x, y| x.strength == y.strength) {
        let mut layers = vec![vec![]; 257];
        for g in group {
            for e in enchants {
                if e.cost > budget - g.cost {
                    break;
                }
                let [c, h, m, v] = std::array::from_fn(|i| g.ratings[i] + e.ratings[i]);
                let sum = c + h + m + v;
                let layer = &mut layers[sum];
                if layer.is_empty() {
                    layer.resize(choose3(sum + 3), u64::MAX);
                }
                // High bits order by price, then canonical gem and scroll indices.
                let entry = (u64::from(g.cost + e.cost) << 32) | u64::from((g.code << 10) | e.code);
                let best = &mut layer[rank(h, m, v)];
                *best = (*best).min(entry);
            }
        }
        for entry in layers.into_iter().flatten().filter(|&v| v != u64::MAX) {
            w.write_all(&entry.to_le_bytes())?;
        }
    }
    Ok(())
}

fn main() -> io::Result<()> {
    let mut raw = vec![];
    io::stdin().read_to_end(&mut raw)?;
    let mut input = raw
        .chunks_exact(4)
        .map(|p| u32::from_le_bytes(p.try_into().unwrap()));
    let budget = input.next().unwrap();
    let n = input.next().unwrap();
    let m = input.next().unwrap();
    assert_eq!(raw.len(), 12 + 28 * (n as usize + m as usize));
    let gems = rows(&mut input, n, 21);
    let enchants = rows(&mut input, m, 10);
    assert!(gems.iter().all(|v| v.cost <= budget));
    let mut w = io::BufWriter::new(io::stdout().lock());
    join(&mut w, gems, &enchants, budget)?;
    w.flush()
}

#[test]
fn each_secondary_split_has_a_unique_index() {
    for n in 0..=32 {
        let mut seen = vec![false; choose3(n + 3)];
        for h in 0..=n {
            for m in 0..=n - h {
                for v in 0..=n - h - m {
                    assert!(!std::mem::replace(&mut seen[rank(h, m, v)], true));
                }
            }
        }
        assert!(seen.iter().all(|&x| x));
    }
}
