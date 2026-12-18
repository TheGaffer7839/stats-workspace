"""Supplemental estimates from complete cases. Never replace the primary test."""

import numpy as np
from scipy import stats

from contract import CI, Stat

INDEPENDENT = {"welch_t", "student_t", "mann_whitney"}
CORRELATIONS = {"pearson", "spearman", "kendall"}
PERMUTATION = INDEPENDENT | {"proportions_z"}
BOOTSTRAP = (
    PERMUTATION | CORRELATIONS | {"paired_t", "wilcoxon", "one_sample_t", "z_test"}
)


def samples(method, frame, config):
    if method in CORRELATIONS:
        return frame.x.to_numpy(), frame.y.to_numpy()
    if method in INDEPENDENT or method == "proportions_z":
        labels = frame.group.astype(str)
        groups = [
            frame.loc[labels == label] for label in (config.group_a, config.group_b)
        ]
        if method == "proportions_z":
            counts = np.array([[g.successes.iloc[0], g.trials.iloc[0]] for g in groups])
            if (counts != np.floor(counts)).any():
                raise ValueError("Resampling requires whole successes and trials")
            return counts.astype(int)
        return tuple(g.value.to_numpy() for g in groups)
    if method in {"paired_t", "wilcoxon"}:
        return (frame.post - frame.pre).to_numpy(), None
    return frame.value.to_numpy(), None


def estimate(method, a, b):
    if method == "mann_whitney":
        # U divided by the number of cross-group pairs, giving half credit for ties.
        ranks = stats.rankdata(np.concatenate([a, b], axis=-1), axis=-1)
        n = a.shape[-1]
        return (ranks[..., :n].sum(axis=-1) - n * (n + 1) / 2) / (n * b.shape[-1])
    if method in INDEPENDENT:
        return a.mean(axis=-1) - b.mean(axis=-1)
    if method == "proportions_z":
        return a[0] / a[1] - b[0] / b[1]
    if method == "wilcoxon":
        return np.median(a, axis=-1)
    if method == "kendall":
        return stats.kendalltau(a, b, axis=-1).statistic
    if method in CORRELATIONS:
        if method == "spearman":
            a, b = stats.rankdata(a, axis=-1), stats.rankdata(b, axis=-1)
        a = a - a.mean(axis=-1, keepdims=True)
        b = b - b.mean(axis=-1, keepdims=True)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.clip(
                (a * b).sum(axis=-1)
                / np.linalg.norm(a, axis=-1)
                / np.linalg.norm(b, axis=-1),
                -1,
                1,
            )
    return a.mean(axis=-1)


def draws(method, a, b, request):
    rng = np.random.default_rng(request.seed % (1 << 128))
    n = request.n_resamples
    permute = request.kind == "permutation"
    if method == "proportions_z":
        (x, m), (y, k) = a, b
        if permute:
            successes = rng.hypergeometric(x + y, m + k - x - y, m, size=n)
            return successes / m - (x + y - successes) / k
        return rng.binomial(m, x / m, n) / m - rng.binomial(k, y / k, n) / k

    # Bound the size of temporary arrays even for many resamples.
    width = len(a) + (len(b) if b is not None else 0)
    batch = max(1, min(256, 250_000 // width))
    results = np.empty(n)
    if permute:
        pool = np.concatenate([a, b])
    for start in range(0, n, batch):
        size = min(batch, n - start)
        if permute:
            shuffled = rng.permuted(np.broadcast_to(pool, (size, width)), axis=1)
            left, right = shuffled[:, : len(a)], shuffled[:, len(a) :]
        else:
            idx = rng.integers(len(a), size=(size, len(a)))
            left = a[idx]
            if method in INDEPENDENT:
                right = rng.choice(b, size=(size, len(b)))
            else:
                right = b[idx] if b is not None else None
        results[start : start + size] = estimate(method, left, right)
    return results


def supplement(method, frame, config, request):
    a, b = samples(method, frame, config)
    observed = float(estimate(method, a, b))
    values = draws(method, a, b, request)
    if request.kind == "permutation":
        center = 0.5 if method == "mann_whitney" else 0
        distance = abs(observed - center)
        extreme = np.count_nonzero(np.abs(values - center) >= distance * (1 - 1e-14))
        return Stat(
            name="permutation_p",
            value=(1 + int(extreme)) / (len(values) + 1),
            note="permutation",
        )
    valid = values[np.isfinite(values)]
    if len(valid) < 2:
        raise ValueError("Not enough defined bootstrap estimates")
    tail = (1 - config.confidence_level) / 2
    lo, hi = np.quantile(valid, [tail, 1 - tail])
    return Stat(
        name="bootstrap_ci",
        value=observed,
        note="bootstrap",
        ci=CI(
            lower=float(lo),
            upper=float(hi),
            level=config.confidence_level,
            method="percentile bootstrap",
        ),
    )
