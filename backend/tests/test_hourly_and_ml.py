from __future__ import annotations

import io
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from app.services.forecasting import (
    HAS_LGBM,
    HAS_STATSMODELS,
    HAS_XGB,
    _chronological_backtest,
)


def test_ml_libraries_available_and_fit():
    assert HAS_LGBM is True
    assert HAS_XGB is True
    assert HAS_STATSMODELS is True

    # 80 days with clear weekly + slight upward trend
    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    t = np.arange(80, dtype=float)
    pattern = np.array([20, 22, 25, 28, 38, 55, 48], dtype=float)
    y = np.tile(pattern, 12)[:80] + 0.15 * t
    df = pd.DataFrame({"ds": dates, "y": y})

    bt = _chronological_backtest(df, season_len=7, test_window=7, n_splits=2)
    results = bt["model_results"]
    assert "seasonal_naive" in results
    assert "moving_average" in results
    assert "ets_holt_winters" in results
    assert "lightgbm" in results
    assert "xgboost" in results
    # Winner must achieve valid non-negative WAPE <= best baseline
    best_base = min(results["seasonal_naive"]["metrics"]["wape"], results["moving_average"]["metrics"]["wape"])
    assert results[bt["winner"]]["metrics"]["wape"] <= best_base + 1e-6


def test_hourly_backtest_with_timestamps():
    rng = np.random.default_rng(42)
    hours = pd.date_range("2025-01-01 00:00", periods=168, freq="h")
    diurnal = np.array([0 if h.hour < 8 or h.hour > 20 else 10 + 5 * np.sin((h.hour - 8) / 12 * np.pi) for h in hours])
    y = np.clip(diurnal + rng.normal(0, 0.5, size=len(hours)), 0, None)
    df = pd.DataFrame({"ds": hours, "y": y, "hour": hours.hour})
    bt = _chronological_backtest(df, season_len=24, test_window=24, n_splits=2, has_hour=True)
    assert bt["winner"] in bt["model_results"]
    assert bt["model_results"][bt["winner"]]["metrics"]["wape"] < 0.35
