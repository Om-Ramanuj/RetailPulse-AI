from __future__ import annotations

import numpy as np
import pandas as pd

from app.services.forecasting import (
    _build_time_features,
    _chronological_backtest,
    compute_metrics,
)


def test_no_future_leakage_in_features():
    dates = pd.date_range("2025-01-01", periods=30, freq="D")
    y = np.arange(1, 31, dtype=float)
    df = pd.DataFrame({"ds": dates, "y": y})
    feat = _build_time_features(df, target_col="y", season_lag=7)
    # Row t must never see y[t] inside lag_1 or roll_mean_s
    for idx in range(1, len(feat)):
        assert feat.iloc[idx]["lag_1"] == y[idx - 1]
    assert np.isnan(feat.iloc[0]["lag_1"])
    assert np.isnan(feat.iloc[0]["roll_mean_s"])


def test_metrics_computation():
    yt = np.array([10.0, 20.0, 30.0])
    yp = np.array([12.0, 18.0, 33.0])
    lo = np.array([9.0, 15.0, 28.0])
    hi = np.array([14.0, 22.0, 35.0])
    m = compute_metrics(yt, yp, lo, hi)
    assert round(m["mae"], 3) == round((2 + 2 + 3) / 3, 3)
    assert round(m["wape"], 4) == round(7 / 60, 4)
    assert m["interval_coverage"] == 1.0


def test_chronological_backtest_selects_valid_winner():
    dates = pd.date_range("2025-01-01", periods=90, freq="D")
    # Clean weekly seasonal pattern: seasonal naive should score near 0 WAPE
    pattern = np.array([10, 12, 15, 18, 25, 40, 35], dtype=float)
    y = np.tile(pattern, 13)[:90]
    df = pd.DataFrame({"ds": dates, "y": y})
    bt = _chronological_backtest(df, season_len=7, test_window=7, n_splits=2)
    assert "seasonal_naive" in bt["model_results"]
    assert "moving_average" in bt["model_results"]
    winner = bt["winner"]
    assert winner in bt["model_results"]
    # Selected model must never be worse than best baseline
    best_base = min(
        bt["model_results"]["seasonal_naive"]["metrics"]["wape"],
        bt["model_results"]["moving_average"]["metrics"]["wape"],
    )
    assert bt["model_results"][winner]["metrics"]["wape"] <= best_base + 1e-6


def test_short_series_fallback():
    dates = pd.date_range("2025-01-01", periods=5, freq="D")
    df = pd.DataFrame({"ds": dates, "y": [3, 4, 5, 4, 6]})
    bt = _chronological_backtest(df, season_len=7, test_window=7, n_splits=2)
    assert bt["is_fallback"] is True
    assert bt["winner"] == "moving_average"
