from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

import pandas as pd

SUPPORTED_CURRENCIES: Dict[str, str] = {
    "INR": "₹",
    "GBP": "£",
    "USD": "$",
    "EUR": "€",
    "AED": "AED ",
    "SGD": "S$",
    "CAD": "CA$",
    "AUD": "A$",
    "JPY": "¥",
    "UNKNOWN": "",
}

SYMBOL_TO_CURRENCY: Dict[str, str] = {
    "₹": "INR",
    "rs.": "INR",
    "rs ": "INR",
    "inr": "INR",
    "£": "GBP",
    "gbp": "GBP",
    "€": "EUR",
    "eur": "EUR",
    "$": "USD",
    "usd": "USD",
    "¥": "JPY",
    "jpy": "JPY",
}


def normalize_currency_code(code: Optional[str]) -> str:
    if not code:
        return "UNKNOWN"
    c = str(code).strip().upper()
    if not c or c in ("NONE", "NULL", "N/A", "UNKNOWN", "UNSET"):
        return "UNKNOWN"
    if len(c) == 3 and c.isalpha():
        return c
    return "UNKNOWN"


def detect_dataset_currency(
    df: pd.DataFrame,
    filename: str = "",
    country_hint: str = "",
) -> Tuple[str, float, str]:
    """Detect likely currency from data symbols, headers, or filename hints.

    Returns (currency_code, confidence_0_to_1, reason).
    Never invents or converts values; returns 'UNKNOWN' when uncertain.
    """
    symbol_counts: Dict[str, int] = {}
    sample_df = df.head(500)

    # 1. Check explicit currency column if present
    for col in sample_df.columns:
        norm = re.sub(r"[^a-z0-9]+", "_", str(col).strip().lower()).strip("_")
        if norm in ("currency", "currency_code", "curr"):
            vals = sample_df[col].dropna().astype(str).str.strip().str.upper()
            if not vals.empty:
                top_val = vals.mode().iloc[0]
                code = normalize_currency_code(top_val)
                if code != "UNKNOWN":
                    return code, 0.98, f"Explicit '{col}' column contains '{code}'."

    # 2. Scan string/price columns for currency symbols
    for col in sample_df.columns:
        if sample_df[col].dtype == object or pd.api.types.is_string_dtype(sample_df[col]):
            series_str = sample_df[col].dropna().astype(str).head(200)
            for val in series_str:
                low = val.lower()
                for sym, cur in SYMBOL_TO_CURRENCY.items():
                    if sym in low:
                        symbol_counts[cur] = symbol_counts.get(cur, 0) + 1

    if symbol_counts:
        best_cur, best_cnt = max(symbol_counts.items(), key=lambda x: x[1])
        if best_cnt >= 3:
            return best_cur, 0.90, f"Detected '{best_cur}' currency symbols in {best_cnt} sampled cell(s)."

    # 3. Structural/dataset hints (lower confidence — requires retailer confirmation)
    lower_cols = {str(c).strip().lower() for c in df.columns}
    lower_name = (filename or "").lower()
    if "dmart" in lower_name or "mrp" in lower_cols:
        return "INR", 0.65, "Detected Indian retail conventions (MRP / DMart filename). Please confirm INR (₹)."
    if "uci" in lower_name or ("stockcode" in lower_cols and "invoiceno" in lower_cols and "country" in lower_cols):
        return "GBP", 0.65, "Detected UCI Online Retail conventions. Please confirm GBP (£)."

    if country_hint:
        ch = country_hint.strip().lower()
        if "india" in ch:
            return "INR", 0.50, "Suggested INR based on store country. Please confirm."
        if "united kingdom" in ch or ch in ("uk", "gb"):
            return "GBP", 0.50, "Suggested GBP based on store country. Please confirm."
        if "united states" in ch or ch in ("us", "usa"):
            return "USD", 0.50, "Suggested USD based on store country. Please confirm."

    return "UNKNOWN", 0.0, "Currency could not be detected from the file. Please select your currency."


def resolve_effective_currency(
    tenant_currency: Optional[str],
    tenant_confirmed: bool = False,
    dataset_currency: Optional[str] = None,
    dataset_confirmed: bool = False,
) -> Dict[str, Any]:
    """Return effective currency code, confirmation status, and warning if unknown/unconfirmed."""
    ds_cur = normalize_currency_code(dataset_currency)
    tn_cur = normalize_currency_code(tenant_currency)

    if ds_cur != "UNKNOWN":
        code = ds_cur
        confirmed = bool(dataset_confirmed)
    elif tn_cur != "UNKNOWN":
        code = tn_cur
        confirmed = bool(tenant_confirmed)
    else:
        code = "UNKNOWN"
        confirmed = False

    warning: Optional[str] = None
    if code == "UNKNOWN":
        warning = "Currency is unknown. Numbers are shown without a currency symbol—confirm your currency in Store Settings or Data Management."
    elif not confirmed:
        warning = f"Detected currency '{code}' is not yet confirmed. Verify it in Store Settings or Data Management."

    return {
        "currency": code,
        "currency_confirmed": confirmed,
        "currency_warning": warning,
    }
