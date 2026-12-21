"""Offline tests for ``app/services/mos.py`` (ADR 0107)."""

from __future__ import annotations

import math

import pytest

from app.services.mos import (
    MOS_MODELS,
    TERRAIN_FEATURE_NAMES,
    EnsembleDayInputs,
    LightGBMModel,
    MosBundle,
    apply_cqr_interval,
    build_mos_features,
    conformal_q_hat,
    empirical_rain_probability_1mm,
    predict_mos_with_fallback,
)

# Minimal LightGBM v4 numeric text model with two trees:
# Tree 0: splits feature 0 at 10.0 (decision_type=2: default_left=True, missing_type=None -> NaN maps to 0.0)
#   feature 0 <= 10.0 -> leaf 0 (0.5)
#   feature 0 >  10.0 -> leaf 1 (1.5)
# Tree 1: single constant leaf (-0.25); leaf_value already includes shrinkage
SAMPLE_LGB_V4 = """tree
version=v4
num_class=1
num_tree_per_iteration=1
label_index=0
max_feature_idx=1
objective=regression_l1

Tree=0
num_leaves=2
num_cat=0
split_feature=0
threshold=10.0
decision_type=2
left_child=-1
right_child=-2
leaf_value=0.5 1.5
is_linear=0
shrinkage=1

Tree=1
num_leaves=1
num_cat=0
leaf_value=-0.25
is_linear=0
shrinkage=0.03

end of trees
"""

# Tree with missing_type=Zero (decision_type = 2 | (1 << 2) = 6, default_left=True)
MISSING_ZERO_LGB_V4 = """tree
version=v4
num_class=1
max_feature_idx=0

Tree=0
num_leaves=2
num_cat=0
split_feature=0
threshold=5.0
decision_type=6
left_child=-2
right_child=-1
leaf_value=1.0 9.0
is_linear=0
shrinkage=1
"""


def _sample_inputs(
    *,
    best_match: float | None = 12.0,
    models: dict[str, float | None] | None = None,
) -> EnsembleDayInputs:
    default_models: dict[str, float | None] = {
        "meteofrance_seamless": 11.0,
        "ecmwf_ifs025": 13.0,
        "ecmwf_aifs025_single": 12.0,
        "icon_seamless": 14.0,
        "gfs_seamless": 10.0,
    }
    return EnsembleDayInputs(
        lead_days=1,
        doy=180,
        best_match=best_match,
        models=default_models if models is None else models,
        cloud_night_mean=40.0,
        cloud_day_mean=50.0,
        diurnal_range_ens=8.0,
        wind_ens_mean=4.0,
        rain_ens_mean=1.2,
        rain_frac_1mm=0.4,
        rain_frac_01mm=0.6,
        tx_ens_mean=18.0,
        tn_ens_mean=10.0,
    )


def test_build_mos_features_excludes_coordinates_by_default() -> None:
    feats = build_mos_features("tx", _sample_inputs())
    for forbidden in ("station_lat", "station_lon", "station_alt", "model_elev", "delta_alt"):
        assert forbidden not in feats
    assert feats["tx_ens_n"] == 5.0
    assert feats["tx_ens_mean"] == pytest.approx(12.0)
    assert feats["tx_ens_median"] == pytest.approx(12.0)
    assert feats["tx_ens_min"] == pytest.approx(10.0)
    assert feats["tx_ens_max"] == pytest.approx(14.0)
    assert feats["tx_ens_range"] == pytest.approx(4.0)
    assert feats["tx_ens_std"] == pytest.approx(math.sqrt(2.0))
    assert feats["tx_icon_seamless_diff"] == pytest.approx(2.0)
    assert feats["tx_gfs_seamless_diff"] == pytest.approx(-2.0)


def test_build_mos_features_keeps_missing_values_as_none() -> None:
    inputs = _sample_inputs(models={"meteofrance_seamless": 10.0, "ecmwf_ifs025": None})
    feats = build_mos_features("tn", inputs)
    assert feats["tn_ens_n"] == 1.0
    assert feats["tn_ecmwf_ifs025_diff"] is None
    assert feats["tn_meteofrance_seamless_diff"] == pytest.approx(0.0)

    empty = _sample_inputs(models={m: None for m in MOS_MODELS})
    feats_empty = build_mos_features("rr", empty)
    assert feats_empty["rr_ens_n"] == 0.0
    assert feats_empty["rr_ens_mean"] is None
    assert feats_empty["rr_ens_std"] is None


def test_empirical_rain_probability_1mm() -> None:
    assert empirical_rain_probability_1mm({m: None for m in MOS_MODELS}) is None
    prob = empirical_rain_probability_1mm(
        {
            "meteofrance_seamless": 0.9,
            "ecmwf_ifs025": 1.0,
            "ecmwf_aifs025_single": 3.5,
            "icon_seamless": None,
            "gfs_seamless": 0.0,
        }
    )
    assert prob == pytest.approx(0.5)


def test_conformal_q_hat_and_apply_cqr_interval() -> None:
    # Scores: max(lo - y, y - hi) -> [0, 1, 2, 3, 4], n=5, target=0.80 -> rank=min(5, ceil(4.8))=5 -> 4.0
    q_hat = conformal_q_hat(
        y_true=[0.0, 2.0, 3.0, 4.0, 5.0],
        q_lo=[0.0, 0.0, 0.0, 0.0, 0.0],
        q_hi=[1.0, 1.0, 1.0, 1.0, 1.0],
        target_coverage=0.80,
    )
    assert q_hat == pytest.approx(4.0)

    lo, hi = apply_cqr_interval(5.0, 3.0, 1.5, min_value=0.0)
    # Crossing guard sets hi_raw = max(3.0, 5.0) = 5.0 before expanding by 1.5
    assert lo == pytest.approx(3.5)
    assert hi == pytest.approx(6.5)

    lo_clamped, hi_clamped = apply_cqr_interval(0.5, 2.0, 1.2, min_value=0.0)
    assert lo_clamped == pytest.approx(0.0)
    assert hi_clamped == pytest.approx(3.2)

    with pytest.raises(ValueError, match="equal length"):
        conformal_q_hat([1.0], [0.0, 0.0], [2.0])
    with pytest.raises(ValueError, match="target_coverage"):
        conformal_q_hat([1.0], [0.0], [2.0], target_coverage=1.0)


def test_lightgbm_v4_evaluator_and_rejection_guards() -> None:
    model = LightGBMModel.from_text(SAMPLE_LGB_V4)
    assert model.predict([5.0, 0.0]) == pytest.approx(0.25)  # 0.5 + (-0.25)
    assert model.predict([15.0, 0.0]) == pytest.approx(1.25)  # 1.5 + (-0.25)
    # missing_type=None treats missing/NaN as 0.0 -> 0.0 <= 10.0 -> leaf 0
    assert model.predict([None, 0.0]) == pytest.approx(0.25)
    assert model.predict([math.nan, 0.0]) == pytest.approx(0.25)

    m_zero = LightGBMModel.from_text(MISSING_ZERO_LGB_V4)
    # decision_type=6 (default_left, missing_type=Zero): 0.0 and None go to left_child (-2 -> leaf index 1 -> 9.0)
    assert m_zero.predict([0.0]) == pytest.approx(9.0)
    assert m_zero.predict([None]) == pytest.approx(9.0)
    # Non-zero value above threshold 5.0 goes to right_child (-1 -> leaf index 0 -> 1.0)
    assert m_zero.predict([6.0]) == pytest.approx(1.0)
    # Non-zero value <= threshold 5.0 goes to left_child (-2 -> leaf index 1 -> 9.0)
    assert m_zero.predict([1.0]) == pytest.approx(9.0)

    with pytest.raises(ValueError, match="categorical"):
        LightGBMModel.from_text(SAMPLE_LGB_V4.replace("num_cat=0", "num_cat=1", 1))
    with pytest.raises(ValueError, match="linear"):
        LightGBMModel.from_text(SAMPLE_LGB_V4.replace("is_linear=0", "is_linear=1", 1))
    with pytest.raises(ValueError, match="num_class=1"):
        LightGBMModel.from_text(SAMPLE_LGB_V4.replace("num_class=1", "num_class=3"))


def test_predict_mos_with_fallback_and_cqr() -> None:
    inputs = _sample_inputs(best_match=12.5)

    # No bundle -> clean fallback to best_match
    r_none = predict_mos_with_fallback("tx", inputs, None)
    assert r_none.source == "best_match"
    assert r_none.value == pytest.approx(12.5)
    assert r_none.lower is None and r_none.upper is None
    assert r_none.fallback_reason == "no_model"

    # Missing best_match -> None (never fabricated)
    r_no_bm = predict_mos_with_fallback("tx", _sample_inputs(best_match=None), None)
    assert r_no_bm.value is None
    assert r_no_bm.fallback_reason == "missing_best_match"

    # Insufficient models -> fallback
    res_model = LightGBMModel.from_text(SAMPLE_LGB_V4)
    bundle = MosBundle(
        feature_names=("tx_ens_mean", "tx_ens_std"),
        residual_model=res_model,
        q10_model=LightGBMModel.from_text(SAMPLE_LGB_V4.replace("0.5 1.5", "-1.0 -1.5").replace("-0.25", "0.0")),
        q90_model=LightGBMModel.from_text(SAMPLE_LGB_V4.replace("0.5 1.5", "1.0 1.5").replace("-0.25", "0.0")),
        cqr_q_hat=0.2,
        target_coverage=0.80,
        min_models=3,
    )
    r_few = predict_mos_with_fallback("tx", _sample_inputs(best_match=12.5, models={"meteofrance_seamless": 11.0}), bundle)
    assert r_few.source == "best_match"
    assert r_few.fallback_reason == "insufficient_models"

    # Full bundle -> ens_mean (12.0) + residual (1.25) = 13.25; q10=-1.5, q90=1.5, cqr_q_hat=0.2 -> [10.3, 13.7]
    r_ok = predict_mos_with_fallback("tx", inputs, bundle)
    assert r_ok.source == "mos"
    assert r_ok.fallback_reason is None
    assert r_ok.value == pytest.approx(13.25)
    assert r_ok.lower == pytest.approx(10.3)
    assert r_ok.upper == pytest.approx(13.7)
    assert r_ok.coverage_target == pytest.approx(0.80)
    assert r_ok.model_count == 5

    # Without CQR models -> bounds stay None (never fabricated)
    bundle_no_cqr = MosBundle(feature_names=("tx_ens_mean", "tx_ens_std"), residual_model=res_model)
    r_no_cqr = predict_mos_with_fallback("tx", inputs, bundle_no_cqr)
    assert r_no_cqr.source == "mos"
    assert r_no_cqr.lower is None and r_no_cqr.upper is None
    assert r_no_cqr.coverage_target is None


def test_predict_probability_and_rain_prob_fallback() -> None:
    zero_margin = LightGBMModel.from_text(SAMPLE_LGB_V4.replace("0.5 1.5", "0.0 0.0").replace("-0.25", "0.0"))
    assert zero_margin.predict_probability([5.0, 0.0]) == pytest.approx(0.5)

    extreme = LightGBMModel.from_text(SAMPLE_LGB_V4.replace("0.5 1.5", "-200.0 200.0").replace("-0.25", "0.0"))
    assert extreme.predict_probability([5.0, 0.0]) == pytest.approx(1.0 / (1.0 + math.exp(60.0)))
    assert extreme.predict_probability([15.0, 0.0]) == pytest.approx(1.0 / (1.0 + math.exp(-60.0)))

    rr_inputs = _sample_inputs(
        best_match=2.0,
        models={
            "meteofrance_seamless": 0.0,
            "ecmwf_ifs025": 2.0,
            "ecmwf_aifs025_single": 3.0,
            "icon_seamless": 0.5,
            "gfs_seamless": 0.0,
        },
    )
    res_model = LightGBMModel.from_text(SAMPLE_LGB_V4)
    # 2/5 models >= 1.0 mm -> empirical 0.4
    prob_model = LightGBMModel.from_text(SAMPLE_LGB_V4.replace("0.5 1.5", "1.0 2.0").replace("-0.25", "0.0"))
    bundle_rp = MosBundle(
        feature_names=("rr_ens_mean", "rr_ens_std"),
        residual_model=res_model,
        rain_prob_model=prob_model,
        rain_prob_feature_names=("rain_frac_1mm", "rr_ens_mean"),
    )
    r_rp = predict_mos_with_fallback("rr", rr_inputs, bundle_rp, min_value=0.0)
    assert r_rp.source == "mos"
    assert r_rp.rain_prob_1mm == pytest.approx(1.0 / (1.0 + math.exp(-1.0)), abs=1e-4)

    # Missing feature name in rain_prob_feature_names falls back to empirical_rain_probability_1mm (0.4)
    bundle_bad_rp = MosBundle(
        feature_names=("rr_ens_mean", "rr_ens_std"),
        residual_model=res_model,
        rain_prob_model=prob_model,
        rain_prob_feature_names=("nonexistent_feature", "rr_ens_mean"),
    )
    r_fb = predict_mos_with_fallback("rr", rr_inputs, bundle_bad_rp, min_value=0.0)
    assert r_fb.rain_prob_1mm == pytest.approx(0.4)


def test_terrain_shelter_features_and_missing_terrain_fallback() -> None:
    base_inputs = _sample_inputs(best_match=4.5)
    feats_off = build_mos_features("ws", base_inputs)
    for name in TERRAIN_FEATURE_NAMES:
        assert name not in feats_off

    feats_none = build_mos_features("ws", base_inputs, include_terrain=True)
    for name in TERRAIN_FEATURE_NAMES:
        assert feats_none[name] is None

    terrain_inputs = EnsembleDayInputs(
        lead_days=1,
        doy=180,
        best_match=4.5,
        models=base_inputs.models,
        svf=0.885,
        tpi_500m=-5.71,
        sx_mean=6.94,
        sx_max=13.9,
        sx_upwind=9.2,
    )
    feats_on = build_mos_features("ws", terrain_inputs, include_terrain=True)
    assert feats_on["svf"] == pytest.approx(0.885)
    assert feats_on["tpi_500m"] == pytest.approx(-5.71)
    assert feats_on["sx_mean"] == pytest.approx(6.94)
    assert feats_on["sx_max"] == pytest.approx(13.9)
    assert feats_on["sx_upwind"] == pytest.approx(9.2)

    res_model = LightGBMModel.from_text(SAMPLE_LGB_V4)
    terrain_bundle = MosBundle(
        feature_names=("sx_mean", "tpi_500m"),
        residual_model=res_model,
        use_terrain=True,
    )
    # All 5 terrain fields missing -> explicit fallback to best_match with fallback_reason="missing_terrain"
    r_missing = predict_mos_with_fallback("ws", base_inputs, terrain_bundle)
    assert r_missing.source == "best_match"
    assert r_missing.value == pytest.approx(4.5)
    assert r_missing.fallback_reason == "missing_terrain"

    # Terrain supplied -> MOS prediction runs (sx_mean=6.94 <= 10.0 -> 0.5 - 0.25 = +0.25 -> ens_mean 12.0 + 0.25)
    r_ok = predict_mos_with_fallback("ws", terrain_inputs, terrain_bundle)
    assert r_ok.source == "mos"
    assert r_ok.fallback_reason is None
    assert r_ok.value == pytest.approx(12.25)


def _constant_model_text(value: float, objective: str = "regression") -> str:
    return (
        "tree\nversion=v4\nnum_class=1\nnum_tree_per_iteration=1\nlabel_index=0\nmax_feature_idx=0\n"
        f"objective={objective}\n\nTree=0\nnum_leaves=1\nnum_cat=0\nleaf_value={value}\nis_linear=0\nshrinkage=1\n\n"
        "end of trees\n"
    )


def test_cqr_refuses_a_calibration_set_too_small_for_its_coverage() -> None:
    # n = 3 at 80 %: ceil(4 * 0.8) = 4 > 3, the finite-sample quantile is +inf, not the largest score.
    with pytest.raises(ValueError):
        conformal_q_hat([1.0, 2.0, 3.0], [0.0, 0.0, 0.0], [0.5, 0.5, 0.5], target_coverage=0.8)
    assert conformal_q_hat([1.0, 2.0, 3.0, 4.0], [0.0] * 4, [0.5] * 4, target_coverage=0.8) == pytest.approx(3.5)


def test_a_negative_q_hat_never_crosses_the_interval() -> None:
    lo, hi = apply_cqr_interval(1.0, 2.0, -1.0)
    assert lo <= hi
    assert lo == hi == pytest.approx(1.5)


def test_rain_and_wind_never_go_below_zero_without_a_floor_given() -> None:
    models = {"meteofrance_seamless": 0.1, "ecmwf_ifs025": 0.2, "ecmwf_aifs025_single": 0.0,
              "icon_seamless": 0.1, "gfs_seamless": 0.0}
    rr_inputs = _sample_inputs(best_match=0.2, models=models)
    bundle = MosBundle(
        feature_names=("rr_ens_mean",),
        residual_model=LightGBMModel.from_text(_constant_model_text(-5.0)),
        q10_model=LightGBMModel.from_text(_constant_model_text(-6.0)),
        q90_model=LightGBMModel.from_text(_constant_model_text(-5.5)),
        cqr_q_hat=0.5,
    )
    rr = predict_mos_with_fallback("rr", rr_inputs, bundle)
    assert rr.source == "mos"
    assert rr.value == 0.0
    assert rr.lower == 0.0 and rr.upper is not None and rr.upper >= rr.lower
    ws = predict_mos_with_fallback("ws", _sample_inputs(best_match=0.2, models=models), bundle)
    assert ws.value is None or ws.value >= 0.0


def test_unsupported_lightgbm_objectives_are_refused() -> None:
    for objective in ("poisson", "gamma", "tweedie", "cross_entropy"):
        with pytest.raises(ValueError):
            LightGBMModel.from_text(_constant_model_text(0.5, objective=objective))
    with pytest.raises(ValueError):
        LightGBMModel.from_text("average_output\n" + _constant_model_text(0.5))
    scaled = LightGBMModel.from_text(_constant_model_text(1.0, objective="binary sigmoid:2"))
    assert scaled.predict_probability([0.0]) == pytest.approx(1.0 / (1.0 + math.exp(-2.0)))
