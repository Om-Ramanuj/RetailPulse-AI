# RetailPulse AI — Model Evaluation & Reliability Methodology

## Candidate Models
1. **Seasonal Naive Baseline** (e.g., same day-of-week last week for daily, same hour last week for hourly, same month/lag for monthly).
2. **Moving Average Baseline** (rolling trailing mean, e.g., 7-day / 4-week window).
3. **LightGBM Regressor** (gradient boosted decision trees with lag, rolling, calendar, and price features).
4. **XGBoost Regressor** (gradient boosted trees with regularized depth and early safeguards).
5. **Statsmodels Exponential Smoothing (ETS / Holt-Winters)** where series length supports seasonality.

> **CatBoost** is intentionally omitted to avoid unnecessary heavy dependency overhead unless a measurable gap is proven on a specific dataset.

## Feature Engineering (Zero Future Leakage)
All target-based features strictly use information available prior to prediction time:
- Lags: `lag_1`, `lag_7`, `lag_14`, `lag_28` (scaled to horizon granularity)
- Rolling statistics computed on `shift(1)`: `rolling_mean_7`, `rolling_std_7`, `rolling_mean_28`
- Calendar: `day_of_week`, `is_weekend`, `day_of_month`, `week_of_month`, `month`, `quarter`, `sin/cos` cyclical encoding
- Event flags: known holidays/promotions/closures when recorded
- Historical unit price (lagged/median reference) and category encoding

## Chronological Rolling Backtesting
- Data is **never randomly split**.
- Multiple expanding-window cutoffs evaluate out-of-sample forecasts against realized future periods.
- Metrics computed:
  - **MAE**: Mean Absolute Error (units)
  - **WAPE**: Weighted Absolute Percentage Error (`sum(|y - y_hat|) / sum(|y|)`) — avoids division-by-zero instability of MAPE
  - **RMSE**: Root Mean Squared Error
  - **Forecast Bias**: `sum(y_hat - y) / sum(|y|)` (positive = over-forecasting)
  - **Prediction Interval Coverage**: Fraction of backtest actuals falling inside `[lower_bound, upper_bound]`

## Selection Rules
- The lowest-WAPE model (tie-broken by MAE) wins for a given series/group and horizon.
- **Baseline Protection**: If an advanced ML model fails to beat the simple baseline, the baseline is automatically selected.
- **Insufficient History**: SKUs below minimum observation thresholds fall back to category-level or simple mean/naive forecasts and are explicitly flagged `low` reliability.
- **Uncertainty Ranges**: Derived from empirical out-of-sample backtest residual quantiles (when available), never arbitrary fabricated confidence percentages.

## Prediction Reliability Checks
1. Missing calendar periods are distinguished from confirmed zero sales.
2. Duplicate invoices/lines are surfaced before modeling.
3. Stockout caveat is always attached when inventory availability data is absent.
4. Outliers (IQR / robust z-score spikes) are flagged for Owner review, never silently purged.
5. Demand drift (recent window vs baseline mean shift) flags models for review/retraining.
