//! Constrained residual extrapolation shared by marginal and renewal solvers.
pub(super) fn weights<T, const DEPTH: usize>(
    history: &[T],
    diff: impl Fn(&T) -> &[f64],
) -> Option<[f64; DEPTH]> {
    // Solve min ||sum a_i r_i||^2 with sum a_i=1. A relative diagonal
    // regularizer keeps nearly parallel residuals from dominating.
    let n = history.len();
    let mut gram = [[0.; DEPTH]; DEPTH];
    let mut trace = 0.;
    for i in 0..n {
        for j in 0..=i {
            gram[i][j] = diff(&history[i])
                .iter()
                .zip(diff(&history[j]))
                .map(|(x, y)| x * y)
                .sum();
        }
        trace += gram[i][i];
    }
    let mut a = [0.; DEPTH];
    for i in 0..n {
        for j in 0..=i {
            let v = gram[i][j] - (0..j).map(|k| gram[i][k] * gram[j][k]).sum::<f64>();
            gram[i][j] = if i == j {
                (v + trace * 1e-12).sqrt()
            } else {
                v / gram[j][j]
            };
        }
        a[i] = (1. - (0..i).map(|j| gram[i][j] * a[j]).sum::<f64>()) / gram[i][i];
    }
    for i in (0..n).rev() {
        a[i] = (a[i] - (i + 1..n).map(|j| gram[j][i] * a[j]).sum::<f64>()) / gram[i][i];
    }
    let total = a.iter().sum::<f64>();
    for v in &mut a {
        *v /= total;
        if !v.is_finite() || v.abs() > 32. {
            return None;
        }
    }
    Some(a)
}
