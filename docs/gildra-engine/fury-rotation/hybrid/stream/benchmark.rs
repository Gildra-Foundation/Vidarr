//! Compile in a temporary directory with the production selection and
//! parallel modules. Synthetic keys arrive in ascending order in both modes.
mod parallel;
mod markov {
    pub(crate) use super::parallel;
}
#[allow(dead_code)]
mod selection;

type Row = [u64; 8];

fn score(row: &Row) -> Result<f64, ()> {
    Ok(row[1..].iter().sum::<u64>() as f64)
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let n: usize = args[2].parse().unwrap();
    let rows = (0..n).map(|id| {
        let mut row = [id as u64 % 1024; 8];
        row[0] = id as u64;
        row
    });
    let best = match args[1].as_str() {
        "vector" => {
            let all = rows.collect::<Vec<_>>();
            selection::top_five(n, 1, |i| score(&all[i]).map(|s| (s, all[i]))).unwrap()
        }
        "stream" => selection::stream::top_five(rows, 1, |v| v[0], score).unwrap(),
        _ => panic!("expected vector or stream"),
    };
    assert_eq!(best.len(), 5);
    for (i, pick) in best.iter().enumerate() {
        assert_eq!(pick.index, 1024 * (i + 1) - 1);
        assert_eq!(pick.value[0], pick.index as u64);
        assert_eq!(pick.priority, 7. * 1023.);
    }
    let status = std::fs::read_to_string("/proc/self/status").unwrap();
    let peak = status
        .lines()
        .find(|line| line.starts_with("VmHWM:"))
        .unwrap();
    println!("{}", peak.split_whitespace().nth(1).unwrap());
}
