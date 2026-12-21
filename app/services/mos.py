"""Pure-Python multi-model MOS feature builder, LightGBM evaluator, and CQR calibration helpers.

No ML library (``lightgbm``, ``onnxruntime``) and no network call is needed at run time: exported
LightGBM text models (``version=v4``, numeric regression/quantile trees) can be evaluated directly in
pure Python. Any missing baseline, missing bundle, insufficient model count, or non-finite output
falls back cleanly to ``best_match`` (or ``None`` if ``best_match`` itself is absent), matching ADR 0001.

By default, station-identifying coordinates (``station_lat``, ``station_lon``, ``station_alt``,
``model_elev``, ``delta_alt``) are excluded from the feature dictionary so universal models cannot
extrapolate biases learned on a small station network to unseen points (see ADR 0107).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Optional

MOS_MODELS: tuple[str, ...] = (
    "meteofrance_seamless",
    "ecmwf_ifs025",
    "ecmwf_aifs025_single",
    "icon_seamless",
    "gfs_seamless",
)
MosTarget = Literal["tx", "tn", "ws", "rr"]
_NON_NEGATIVE_TARGETS = frozenset({"ws", "rr"})
# Objectives whose prediction is the raw sum of the trees (``binary`` adds a sigmoid, in predict_probability).
_RAW_SCORE_OBJECTIVES = frozenset({"regression", "regression_l1", "huber", "fair", "quantile", "mape"})
FallbackReason = Literal[
    "missing_best_match",
    "no_model",
    "insufficient_models",
    "missing_ensemble",
    "missing_feature",
    "missing_terrain",
    "non_finite_prediction",
]

TERRAIN_FEATURE_NAMES: tuple[str, ...] = ("svf", "tpi_500m", "sx_mean", "sx_max", "sx_upwind")

DEFAULT_MIN_MODELS = 2
DEFAULT_TARGET_COVERAGE = 0.80

_DECISION_CATEGORICAL = 1
_DECISION_DEFAULT_LEFT = 2
_MISSING_NONE = 0
_MISSING_ZERO = 1
_MISSING_NAN = 2


@dataclass(frozen=True)
class EnsembleDayInputs:
    """Forecast inputs for one place, target variable, day-of-year, and lead time."""

    lead_days: int
    doy: int
    best_match: Optional[float]
    models: Mapping[str, Optional[float]]
    cloud_night_mean: Optional[float] = None
    cloud_day_mean: Optional[float] = None
    diurnal_range_ens: Optional[float] = None
    wind_ens_mean: Optional[float] = None
    rain_ens_mean: Optional[float] = None
    rain_frac_1mm: Optional[float] = None
    rain_frac_01mm: Optional[float] = None
    tx_ens_mean: Optional[float] = None
    tn_ens_mean: Optional[float] = None
    svf: Optional[float] = None
    tpi_500m: Optional[float] = None
    sx_mean: Optional[float] = None
    sx_max: Optional[float] = None
    sx_upwind: Optional[float] = None


@dataclass(frozen=True)
class LightGBMTree:
    """Single numeric decision tree parsed from a LightGBM text model."""

    split_feature: tuple[int, ...]
    threshold: tuple[float, ...]
    decision_type: tuple[int, ...]
    left_child: tuple[int, ...]
    right_child: tuple[int, ...]
    leaf_value: tuple[float, ...]

    def predict(self, features: Sequence[Optional[float]]) -> float:
        node = 0
        while True:
            feat_idx = self.split_feature[node]
            if feat_idx < 0 or feat_idx >= len(features):
                raise ValueError(f"Feature index {feat_idx} out of range for input length {len(features)}")
            raw = features[feat_idx]
            dt = self.decision_type[node]
            default_left = bool(dt & _DECISION_DEFAULT_LEFT)
            missing_type = (dt >> 2) & 3
            if raw is None or not math.isfinite(raw):
                if missing_type == _MISSING_NONE:
                    value = 0.0
                elif missing_type in (_MISSING_ZERO, _MISSING_NAN):
                    nxt = self.left_child[node] if default_left else self.right_child[node]
                    if nxt < 0:
                        return self.leaf_value[~nxt]
                    node = nxt
                    continue
                else:
                    raise ValueError(f"Unsupported LightGBM missing_type: {missing_type}")
            else:
                value = float(raw)
                if missing_type == _MISSING_ZERO and value == 0.0:
                    nxt = self.left_child[node] if default_left else self.right_child[node]
                    if nxt < 0:
                        return self.leaf_value[~nxt]
                    node = nxt
                    continue
            nxt = self.left_child[node] if value <= self.threshold[node] else self.right_child[node]
            if nxt < 0:
                return self.leaf_value[~nxt]
            node = nxt


@dataclass(frozen=True)
class LightGBMModel:
    """Collection of numeric LightGBM trees evaluated as a direct sum (``leaf_value`` includes shrinkage)."""

    trees: tuple[LightGBMTree, ...]
    max_feature_idx: int
    sigmoid: float = 1.0

    @classmethod
    def from_text(cls, text: str) -> LightGBMModel:
        """Parse a numeric single-output LightGBM text model (``num_class=1``, no categorical or linear splits)."""
        header: dict[str, str] = {}
        blocks: list[dict[str, str]] = []
        current: Optional[dict[str, str]] = None
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line == "end of trees":
                break
            if line.startswith("Tree="):
                current = {}
                blocks.append(current)
                continue
            if "=" not in line:
                if current is None and line == "average_output":
                    # LightGBM writes this flag alone on its line for random forests (trees averaged, not summed).
                    header["average_output"] = "1"
                continue
            key, val = line.split("=", 1)
            if current is None:
                header[key] = val
            else:
                current[key] = val

        objective = header.get("objective", "").split()
        if objective and objective[0] not in _RAW_SCORE_OBJECTIVES and objective[0] != "binary":
            # poisson, gamma, tweedie, cross_entropy...: their output is a transform of the raw score this class sums.
            raise ValueError(f"Objective {objective[0]!r} is not supported (raw score is not its prediction)")
        if "average_output" in header:
            raise ValueError("Random-forest models (average_output) are not supported: their trees are averaged, not summed")
        sigmoid = 1.0
        for part in objective[1:]:
            if part.startswith("sigmoid:"):
                sigmoid = float(part.split(":", 1)[1])
        if header.get("num_class", "1") != "1":
            raise ValueError(f"Only single-output models (num_class=1) are supported, got {header.get('num_class')}")
        if not blocks:
            raise ValueError("LightGBM model text contains no trees")
        max_feat_idx = int(header.get("max_feature_idx", "0"))

        trees: list[LightGBMTree] = []
        for idx, block in enumerate(blocks):
            if block.get("is_linear", "0") != "0":
                raise ValueError(f"Tree {idx}: linear trees are not supported")
            if block.get("num_cat", "0") != "0":
                raise ValueError(f"Tree {idx}: categorical splits are not supported")
            num_leaves = int(block["num_leaves"])
            leaves = tuple(float(x) for x in block["leaf_value"].split())
            if len(leaves) != num_leaves:
                raise ValueError(f"Tree {idx}: expected {num_leaves} leaf values, got {len(leaves)}")
            if num_leaves == 1:
                trees.append(LightGBMTree((), (), (), (), (), leaves))
                continue
            split_feature = tuple(int(x) for x in block["split_feature"].split())
            threshold = tuple(float(x) for x in block["threshold"].split())
            decision_type = tuple(int(x) for x in block["decision_type"].split())
            left_child = tuple(int(x) for x in block["left_child"].split())
            right_child = tuple(int(x) for x in block["right_child"].split())
            if any(dt & _DECISION_CATEGORICAL for dt in decision_type):
                raise ValueError(f"Tree {idx}: categorical split flag is not supported")
            expected_nodes = num_leaves - 1
            if not (
                len(split_feature)
                == len(threshold)
                == len(decision_type)
                == len(left_child)
                == len(right_child)
                == expected_nodes
            ):
                raise ValueError(f"Tree {idx}: inconsistent internal node array lengths")
            trees.append(LightGBMTree(split_feature, threshold, decision_type, left_child, right_child, leaves))
        return cls(trees=tuple(trees), max_feature_idx=max_feat_idx, sigmoid=sigmoid)

    def predict(self, features: Sequence[Optional[float]]) -> float:
        """Return the summed residual prediction across all trees."""
        if len(features) <= self.max_feature_idx:
            raise ValueError(f"Expected at least {self.max_feature_idx + 1} features, got {len(features)}")
        total = 0.0
        for tree in self.trees:
            total += tree.leaf_value[0] if not tree.split_feature else tree.predict(features)
        return total

    def predict_probability(self, features: Sequence[Optional[float]]) -> float:
        """Return the logistic sigmoid probability for a binary LightGBM model (margin clamped to ``[-60, 60]``)."""
        margin = self.predict(features)
        if not math.isfinite(margin):
            return margin
        clamped = max(-60.0, min(60.0, self.sigmoid * margin))
        return 1.0 / (1.0 + math.exp(-clamped))


@dataclass(frozen=True)
class MosBundle:
    """Optional residual model bundle for one target variable and lead time."""

    feature_names: tuple[str, ...]
    residual_model: LightGBMModel
    q10_model: Optional[LightGBMModel] = None
    q90_model: Optional[LightGBMModel] = None
    cqr_q_hat: Optional[float] = None
    target_coverage: float = DEFAULT_TARGET_COVERAGE
    min_models: int = DEFAULT_MIN_MODELS
    rain_prob_model: Optional[LightGBMModel] = None
    rain_prob_feature_names: tuple[str, ...] = ()
    use_terrain: bool = False


@dataclass(frozen=True)
class MosEstimate:
    """Post-processed forecast value with optional calibrated interval and explicit provenance."""

    value: Optional[float]
    lower: Optional[float]
    upper: Optional[float]
    coverage_target: Optional[float]
    source: Literal["mos", "best_match"]
    model_count: int
    rain_prob_1mm: Optional[float] = None
    fallback_reason: Optional[FallbackReason] = None


def _finite(val: Optional[float]) -> Optional[float]:
    if val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def empirical_rain_probability_1mm(rain_by_model: Mapping[str, Optional[float]]) -> Optional[float]:
    """Fraction of available models predicting daily precipitation >= 1.0 mm, or ``None`` if none answered."""
    vals = [v for m in MOS_MODELS if (v := _finite(rain_by_model.get(m))) is not None]
    if not vals:
        return None
    return round(sum(1.0 for v in vals if v >= 1.0) / len(vals), 4)


def build_mos_features(
    target: MosTarget,
    inputs: EnsembleDayInputs,
    *,
    include_coordinates: bool = False,
    include_terrain: bool = False,
    station_lat: Optional[float] = None,
    station_lon: Optional[float] = None,
    station_alt: Optional[float] = None,
    model_elev: Optional[float] = None,
) -> dict[str, Optional[float]]:
    """Build the MOS feature mapping for one target day without fabricating missing values.

    When ``include_coordinates`` is ``False`` (the default), station-identifying columns are omitted so
    models trained with Leave-One-Station-Out validation cannot receive memorized coordinates.
    When ``include_terrain`` is ``True``, optional ADR 0106 geometric terrain shelter features
    (``svf``, ``tpi_500m``, ``sx_mean``, ``sx_max``, ``sx_upwind``) are added; absent values remain ``None``.
    """
    valid_vals = [v for m in MOS_MODELS if (v := _finite(inputs.models.get(m))) is not None]
    if valid_vals:
        ens_mean: Optional[float] = sum(valid_vals) / len(valid_vals)
        ens_median: Optional[float] = float(statistics.median(valid_vals))
        ens_min: Optional[float] = min(valid_vals)
        ens_max: Optional[float] = max(valid_vals)
        ens_range: Optional[float] = ens_max - ens_min
        ens_std: Optional[float] = math.sqrt(sum((v - ens_mean) ** 2 for v in valid_vals) / len(valid_vals))
    else:
        ens_mean = ens_median = ens_min = ens_max = ens_range = ens_std = None

    doy_angle = 2.0 * math.pi * inputs.doy / 365.25
    feats: dict[str, Optional[float]] = {
        f"{target}_best_match": _finite(inputs.best_match),
        f"{target}_ens_mean": ens_mean,
        f"{target}_ens_median": ens_median,
        f"{target}_ens_std": ens_std,
        f"{target}_ens_min": ens_min,
        f"{target}_ens_max": ens_max,
        f"{target}_ens_range": ens_range,
        f"{target}_ens_n": float(len(valid_vals)),
        "doy_sin": math.sin(doy_angle),
        "doy_cos": math.cos(doy_angle),
        "cc_night_ens_mean": _finite(inputs.cloud_night_mean),
        "cc_day_ens_mean": _finite(inputs.cloud_day_mean),
        "diurnal_range_ens": _finite(inputs.diurnal_range_ens),
        "rain_frac_1mm": _finite(inputs.rain_frac_1mm),
        "rain_frac_01mm": _finite(inputs.rain_frac_01mm),
    }
    if include_coordinates:
        s_alt = _finite(station_alt)
        m_elev = _finite(model_elev)
        feats["station_lat"] = _finite(station_lat)
        feats["station_lon"] = _finite(station_lon)
        feats["station_alt"] = s_alt
        feats["model_elev"] = m_elev
        feats["delta_alt"] = (s_alt - m_elev) if (s_alt is not None and m_elev is not None) else None
    if include_terrain:
        feats["svf"] = _finite(inputs.svf)
        feats["tpi_500m"] = _finite(inputs.tpi_500m)
        feats["sx_mean"] = _finite(inputs.sx_mean)
        feats["sx_max"] = _finite(inputs.sx_max)
        feats["sx_upwind"] = _finite(inputs.sx_upwind)

    for m in MOS_MODELS:
        mv = _finite(inputs.models.get(m))
        feats[f"{target}_{m}_diff"] = (mv - ens_mean) if (mv is not None and ens_mean is not None) else None

    if target in ("tx", "tn"):
        feats["ws_ens_mean"] = _finite(inputs.wind_ens_mean)
        feats["rr_ens_mean"] = _finite(inputs.rain_ens_mean)
    elif target == "ws":
        feats["tx_ens_mean"] = _finite(inputs.tx_ens_mean)
        feats["tn_ens_mean"] = _finite(inputs.tn_ens_mean)
        feats["rr_ens_mean"] = _finite(inputs.rain_ens_mean)
    else:
        feats["ws_ens_mean"] = _finite(inputs.wind_ens_mean)
        feats["tx_ens_mean"] = _finite(inputs.tx_ens_mean)
        feats["tn_ens_mean"] = _finite(inputs.tn_ens_mean)
    return feats


def conformal_q_hat(
    y_true: Sequence[float],
    q_lo: Sequence[float],
    q_hi: Sequence[float],
    target_coverage: float = DEFAULT_TARGET_COVERAGE,
) -> float:
    """Compute the finite-sample Conformalized Quantile Regression (CQR) adjustment ``q_hat``."""
    n = len(y_true)
    if n == 0 or len(q_lo) != n or len(q_hi) != n:
        raise ValueError("y_true, q_lo, and q_hi must be non-empty sequences of equal length")
    if not (0.0 < target_coverage < 1.0):
        raise ValueError(f"target_coverage must be in (0, 1), got {target_coverage}")

    scores: list[float] = []
    for y, lo, hi in zip(y_true, q_lo, q_hi, strict=True):
        if not (math.isfinite(y) and math.isfinite(lo) and math.isfinite(hi)):
            raise ValueError("Calibration values must be finite")
        hi_adj = max(hi, lo)
        scores.append(max(lo - y, y - hi_adj))
    scores.sort()
    # Order statistic ceil((n + 1) * target_coverage) of the scores (Romano et al. 2019). Past n, the finite-sample
    # quantile is +inf: the set is too small to promise the coverage, so it is refused rather than given its maximum.
    rank = math.ceil((n + 1) * target_coverage)
    if rank > n:
        raise ValueError(
            f"{n} calibration rows cannot give a {target_coverage:.0%} interval (need ceil((n + 1) * coverage) <= n)"
        )
    return float(scores[rank - 1])


def apply_cqr_interval(
    q_lo: float,
    q_hi: float,
    q_hat: float,
    *,
    min_value: Optional[float] = None,
) -> tuple[float, float]:
    """Expand raw quantile predictions ``[q_lo, q_hi]`` by ``q_hat``, guarding against crossing."""
    if not (math.isfinite(q_lo) and math.isfinite(q_hi) and math.isfinite(q_hat)):
        raise ValueError("Quantile bounds and q_hat must be finite")
    hi_raw = max(q_hi, q_lo)
    lo = q_lo - q_hat
    hi = hi_raw + q_hat
    if min_value is not None:
        lo = max(min_value, lo)
    if hi < lo:
        # A negative q_hat (raw quantiles already too wide) can cross them: the interval shrinks to its middle.
        lo = hi = (lo + hi) / 2.0 if min_value is None else max(min_value, (lo + hi) / 2.0)
    return float(lo), float(hi)


def _fallback(
    best_match: Optional[float],
    model_count: int,
    reason: FallbackReason,
    rain_prob_1mm: Optional[float],
) -> MosEstimate:
    return MosEstimate(
        value=best_match,
        lower=None,
        upper=None,
        coverage_target=None,
        source="best_match",
        model_count=model_count,
        rain_prob_1mm=rain_prob_1mm,
        fallback_reason=reason,
    )


def predict_mos_with_fallback(
    target: MosTarget,
    inputs: EnsembleDayInputs,
    bundle: Optional[MosBundle] = None,
    *,
    min_value: Optional[float] = None,
) -> MosEstimate:
    """Apply a residual MOS model over ``ens_mean`` and optional CQR interval, falling back to ``best_match``.

    Rain and wind never go below 0: ``min_value`` defaults to 0.0 for them.
    """
    if min_value is None and target in _NON_NEGATIVE_TARGETS:
        min_value = 0.0
    bm = _finite(inputs.best_match)
    model_count = sum(1 for m in MOS_MODELS if _finite(inputs.models.get(m)) is not None)
    rain_prob = empirical_rain_probability_1mm(inputs.models) if target == "rr" else None

    if bm is None:
        return _fallback(None, model_count, "missing_best_match", rain_prob)
    if bundle is None:
        return _fallback(bm, model_count, "no_model", rain_prob)
    if model_count < bundle.min_models:
        return _fallback(bm, model_count, "insufficient_models", rain_prob)

    if bundle.use_terrain and all(
        _finite(getattr(inputs, name)) is None for name in TERRAIN_FEATURE_NAMES
    ):
        return _fallback(bm, model_count, "missing_terrain", rain_prob)

    feats = build_mos_features(
        target,
        inputs,
        include_coordinates=False,
        include_terrain=bundle.use_terrain,
    )
    ens_mean = feats.get(f"{target}_ens_mean")
    if ens_mean is None:
        return _fallback(bm, model_count, "missing_ensemble", rain_prob)
    for name in bundle.feature_names:
        if name not in feats:
            return _fallback(bm, model_count, "missing_feature", rain_prob)

    vec = [feats[name] for name in bundle.feature_names]
    res = bundle.residual_model.predict(vec)
    if not math.isfinite(res):
        return _fallback(bm, model_count, "non_finite_prediction", rain_prob)
    pred = ens_mean + res
    if min_value is not None:
        pred = max(min_value, pred)

    lo: Optional[float] = None
    hi: Optional[float] = None
    coverage: Optional[float] = None
    if bundle.q10_model is not None and bundle.q90_model is not None and bundle.cqr_q_hat is not None:
        raw_lo = bundle.q10_model.predict(vec)
        raw_hi = bundle.q90_model.predict(vec)
        if math.isfinite(raw_lo) and math.isfinite(raw_hi) and math.isfinite(bundle.cqr_q_hat):
            lo, hi = apply_cqr_interval(ens_mean + raw_lo, ens_mean + raw_hi, bundle.cqr_q_hat, min_value=min_value)
            coverage = bundle.target_coverage

    if target == "rr" and bundle.rain_prob_model is not None and bundle.rain_prob_feature_names:
        if all(name in feats for name in bundle.rain_prob_feature_names):
            p_vec = [feats[name] for name in bundle.rain_prob_feature_names]
            prob = bundle.rain_prob_model.predict_probability(p_vec)
            if math.isfinite(prob):
                rain_prob = round(max(0.005, min(0.995, prob)), 4)

    return MosEstimate(
        value=float(pred),
        lower=lo,
        upper=hi,
        coverage_target=coverage,
        source="mos",
        model_count=model_count,
        rain_prob_1mm=rain_prob,
        fallback_reason=None,
    )


__all__ = [
    "DEFAULT_MIN_MODELS",
    "DEFAULT_TARGET_COVERAGE",
    "EnsembleDayInputs",
    "LightGBMModel",
    "LightGBMTree",
    "MOS_MODELS",
    "MosBundle",
    "MosEstimate",
    "TERRAIN_FEATURE_NAMES",
    "conformal_q_hat",
    "apply_cqr_interval",
    "build_mos_features",
    "empirical_rain_probability_1mm",
    "predict_mos_with_fallback",
]
