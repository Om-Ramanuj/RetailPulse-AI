from __future__ import annotations

import pandas as pd
import pytest

from app.services.ingestion import clean_sales_dataframe, inspect_dataframe


def test_header_mapping_aliases():
    df = pd.DataFrame({
        "Invoice Date": ["2025-01-02", "2025-01-03"],
        "SKU Name": ["Ceramic Mug", "Steel Bottle"],
        "Item Code": ["MUG-01", "BOT-01"],
        "Dept": ["Kitchen", "Outdoor"],
        "Qty": [4, 2],
        "Selling Price": ["$12.50", "£20.00"],
        "Disc": [1.0, 0.0],
        "Receipt No": ["INV100", "INV101"],
    })
    info = inspect_dataframe(df, upload_type="sales")
    pm = info["proposed_mapping"]
    assert pm["transaction_datetime"]["source_column"] == "Invoice Date"
    assert pm["product_name"]["source_column"] == "SKU Name"
    assert pm["sku_id"]["source_column"] == "Item Code"
    assert pm["category"]["source_column"] == "Dept"
    assert pm["quantity"]["source_column"] == "Qty"
    assert pm["unit_price"]["source_column"] == "Selling Price"
    assert pm["discount_amount"]["source_column"] == "Disc"
    assert pm["transaction_id"]["source_column"] == "Receipt No"


def test_cleaning_handles_duplicates_invalid_rows_returns_and_currency():
    df = pd.DataFrame({
        "Sales_Date": [
            "2025-01-01",
            "2025-01-01",  # exact duplicate
            "not-a-date",  # invalid date
            "2025-01-02",  # negative qty return
            "2025-01-03",  # invalid price
            "2025-01-04",  # missing product name
        ],
        "Item": [
            "  blue   mug ",
            "  blue   mug ",
            "Green Plate",
            "Blue Mug",
            "Red Bowl",
            "",
        ],
        "Units": [5, 5, 2, -1, 3, 2],
        "Price": ["£10.00", "£10.00", "15.00", "10.00", "-5.00", "8.00"],
    })
    mapping = {
        "transaction_datetime": "Sales_Date",
        "product_name": "Item",
        "quantity": "Units",
        "unit_price": "Price",
    }
    res = clean_sales_dataframe(df, mapping=mapping, deduplicate_exact=True)
    assert res["total_rows"] == 6
    assert res["duplicate_rows"] == 1
    assert res["rejected_rows"] == 3  # bad date, negative price, blank item
    assert res["valid_rows"] == 2     # row 1 + return row
    assert res["return_rows"] == 1
    assert res["available_granularity"] == "daily"
    assert res["valid_df"]["product_name"].iloc[0] == "Blue Mug"
    assert res["valid_df"]["category"].iloc[0] == "Uncategorized"


def test_empty_dataframe_raises():
    df = pd.DataFrame(columns=["date", "product", "qty", "price"])
    with pytest.raises(ValueError, match="zero rows"):
        clean_sales_dataframe(
            df,
            {"transaction_datetime": "date", "product_name": "product", "quantity": "qty", "unit_price": "price"},
        )


def test_missing_required_mapping_raises():
    df = pd.DataFrame({"date": ["2025-01-01"], "qty": [1]})
    with pytest.raises(ValueError, match="product_name"):
        clean_sales_dataframe(df, {"transaction_datetime": "date", "quantity": "qty"})
