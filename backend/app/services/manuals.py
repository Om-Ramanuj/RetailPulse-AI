from __future__ import annotations

from typing import Dict, List

from fpdf import FPDF

CATEGORY_MANUALS: Dict[str, Dict[str, str | List[str]]] = {
    "grocery_fmcg": {
        "title": "Grocery & FMCG Retail Guide",
        "subtitle": "Beginner-Friendly Manual for Supermarkets, Kirana Stores & Mini-Marts",
        "required_columns": [
            "Date (e.g., invoice_date or transaction_date)",
            "Product Name (e.g., Basmati Rice 5kg, Sunflower Oil 1L)",
            "Quantity Sold (units or packs)",
            "Selling Price per unit",
            "Optional but helpful: Invoice No (for Average Order Value), Time (for peak hours), Category, Store/Branch ID, Purchase Cost",
        ],
        "data_prep": (
            "Export your billing software (POS) sales register to CSV or Excel (.xlsx/.xls). "
            "Keep one row per item sold. Do not delete product returns (negative quantities)—RetailPulse flags them automatically. "
            "Confirm your currency (e.g., INR, GBP, USD) during upload."
        ),
        "metrics_available": (
            "Total revenue, total units sold, best-selling products by quantity and revenue, slow-moving items, "
            "category share, daily/weekly/monthly trends, peak shopping days (and peak hours if timestamps exist), "
            "and Average Order Value (only when invoice/order IDs are present)."
        ),
        "prediction_params": (
            "Historical daily/hourly sales, day of the week (weekend vs weekday), week of the month (payday cycles), "
            "month & season, public holidays/festivals, and promotions (if recorded)."
        ),
        "interpreting_forecasts": (
            "Each forecast shows a predicted quantity plus a realistic range (lower and upper bounds). "
            "Check the Reliability badge: High/Moderate means strong historical backtest accuracy; Low or Insufficient History "
            "means you should treat the number as a rough guide."
        ),
        "festival_patterns": (
            "Staples, snacks, beverages, and cooking oils often shift before major festivals (e.g., Diwali, Christmas, Eid). "
            "RetailPulse compares your past festival periods against normal days and only marks a lift as proven when your own history supports it."
        ),
        "practical_example": (
            "Example: A grocery store uploads 12 months of POS data. RetailPulse identifies Saturday evenings as peak hours, "
            "highlights top-selling edible oils, and warns if stockout data is missing."
        ),
        "limitations": (
            "Forecasts cannot predict sudden supplier shortages, road closures, or unrecorded competitor discounts. "
            "No prediction model is 100% accurate; always pair forecasts with your shelf-stock check."
        ),
    },
    "sweets_bakery": {
        "title": "Sweets & Bakery Retail Guide",
        "subtitle": "Beginner-Friendly Manual for Mithai Shops, Bakeries & Confectioners",
        "required_columns": [
            "Date (and Time if available for morning/evening rush)",
            "Product Name (e.g., Kaju Katli 500g, Chocolate Truffle Cake)",
            "Quantity Sold",
            "Selling Price per unit",
            "Optional: Category (Dry Sweets, Milk Sweets, Cakes), Invoice No, Branch ID",
        ],
        "data_prep": (
            "Include daily item-wise sales from your billing counter. Keep festive gift boxes and loose sweets clearly named "
            "with consistent spelling so RetailPulse groups them accurately."
        ),
        "metrics_available": (
            "Best-selling sweets by weight/packs, highest revenue gift boxes, slow-moving items, weekend vs weekday demand, "
            "and peak counter hours (when timestamps are included)."
        ),
        "prediction_params": (
            "Historical sales, day of week, week of month, seasonal weather/month, and regional/religious festivals "
            "(such as Diwali, Navratri, Uttarayan, Christmas, or Eid based on your city and state settings)."
        ),
        "interpreting_forecasts": (
            "Pay close attention to the upper and lower prediction bounds before preparing perishable batches. "
            "If you have fewer than 2 years of history, annual festival predictions are labeled cautiously."
        ),
        "festival_patterns": (
            "Sweets and bakery demand can spike sharply around specific festivals (for example, Diwali in Vadodara or Christmas in London). "
            "If your uploaded history covers a past festival, RetailPulse measures the exact historical lift per category; "
            "if no prior festival data exists, it labels the expectation as an unverified hypothesis."
        ),
        "practical_example": (
            "Example: A sweets retailer in Vadodara uploads 2024–2025 sales. RetailPulse detects higher demand for Kaju Katli "
            "and Motichoor Laddu during the Diwali window compared to normal weeks, while noting Uttarayan patterns separately."
        ),
        "limitations": (
            "Perishable shelf-life, custom bulk wedding orders, and sudden weather changes are not automatically known "
            "unless recorded in your sales or custom calendar events."
        ),
    },
    "clothing_fashion": {
        "title": "Clothing & Fashion Retail Guide",
        "subtitle": "Beginner-Friendly Manual for Apparel, Footwear & Boutique Stores",
        "required_columns": [
            "Date",
            "Product Name or Style/SKU (e.g., Men Cotton Kurta L, Denim Jeans 32)",
            "Quantity Sold (negative quantities for returns/exchanges)",
            "Selling Price (and Discount Amount if applicable)",
            "Optional: Category (Ethnic Wear, Casual, Kids), Invoice No, Branch ID",
        ],
        "data_prep": (
            "Keep returns and size exchanges as negative quantities so net sales are accurate. "
            "Consistent category names (e.g., 'Ethnic Wear' instead of 'ethnic' and 'ETHNIC') help category comparisons."
        ),
        "metrics_available": (
            "Top-selling styles by units and revenue, slow-moving stock, rising vs declining categories, "
            "return unit counts, and weekend shopping peaks."
        ),
        "prediction_params": (
            "Historical sales, day of week, seasonal month changes, promotions/end-of-season sales, and regional festivals."
        ),
        "interpreting_forecasts": (
            "Fashion items with short lifecycles may show 'Insufficient History' if sold for fewer than 14 days. "
            "Use category-level forecasts when individual new styles lack history."
        ),
        "festival_patterns": (
            "Festivals like Navratri, Diwali, Eid, or Christmas often shift demand toward specific apparel categories. "
            "RetailPulse checks your own historical data before claiming any festival lift."
        ),
        "practical_example": (
            "Example: A boutique compares Ethnic Wear vs Casual Wear sales across Navratri and normal months, "
            "identifying which styles gained momentum and which slow movers need clearance."
        ),
        "limitations": (
            "New fashion launches with zero prior sales cannot be forecasted from history alone. "
            "Size-level stockouts can make past demand look lower than true customer interest."
        ),
    },
    "electronics": {
        "title": "Electronics & Appliances Retail Guide",
        "subtitle": "Beginner-Friendly Manual for Mobile, Computer & Home Appliance Stores",
        "required_columns": [
            "Date",
            "Product Name / Model (e.g., USB-C Charger 20W, Smart TV 43-inch)",
            "Quantity Sold",
            "Selling Price",
            "Optional: Category (Accessories, Mobile, Appliances), Invoice No, Purchase Cost",
        ],
        "data_prep": (
            "Upload item-level billing records. Separate accessories from high-ticket appliances using the Category column "
            "so fast-moving accessories do not mask slow-moving big-ticket items."
        ),
        "metrics_available": (
            "Highest revenue models, highest unit-volume accessories, slow-moving inventory candidates, "
            "Average Order Value (when invoice IDs exist), and gross margin (only when purchase costs are uploaded)."
        ),
        "prediction_params": (
            "Historical sales, day of week, payday week-of-month cycles, seasonal shopping events (e.g., Black Friday, Diwali), "
            "and recorded promotions."
        ),
        "interpreting_forecasts": (
            "High-ticket electronics have lumpy daily sales (0 units on many days, 1–2 on weekends). "
            "Use weekly or monthly horizon forecasts for big-ticket items and daily forecasts for accessories."
        ),
        "festival_patterns": (
            "Seasonal sales and festival offers often drive electronics upgrades. RetailPulse measures your historical "
            "promo and festival windows separately and reports backtest error (WAPE) honestly."
        ),
        "practical_example": (
            "Example: An electronics shop sees accessories driving 65% of unit volume while televisions drive 45% of revenue, "
            "and uses weekly forecasts to plan accessory replenishment."
        ),
        "limitations": (
            "Rapid model obsolescence, manufacturer price drops, and warranty/EMI finance offers are external factors "
            "that historical sales alone cannot anticipate."
        ),
    },
    "pharmacy": {
        "title": "Pharmacy & Wellness Retail Guide",
        "subtitle": "Beginner-Friendly Manual for Retail Chemists & Wellness Stores (Sales Operations Only)",
        "required_columns": [
            "Date (and Time if available)",
            "Product Name / SKU",
            "Quantity Sold",
            "Selling Price",
            "Optional: Category (OTC, Personal Care, Wellness, Supplements), Invoice No, Purchase Cost",
        ],
        "data_prep": (
            "Export non-sensitive item-level sales totals (no patient names or private health records are needed or accepted). "
            "Keep product names and categories consistent."
        ),
        "metrics_available": (
            "Unit demand by product and category, slow-moving OTC/wellness items, peak counter hours (when timestamps exist), "
            "and gross margin (only when purchase-cost files are uploaded)."
        ),
        "prediction_params": (
            "Historical sales volume, day of week, month/seasonality, and public holidays (store closures or reduced hours)."
        ),
        "interpreting_forecasts": (
            "Forecasts estimate general retail unit demand based strictly on past sales quantities. "
            "Always check the Reliability badge and prediction bounds."
        ),
        "festival_patterns": (
            "Public holidays mainly affect pharmacy trading hours and store closures. RetailPulse does not assume "
            "festival spikes without evidence in your own sales history."
        ),
        "practical_example": (
            "Example: A retail pharmacy uploads 12 months of OTC and personal care sales to identify peak morning/evening "
            "counter hours and slow-moving wellness items."
        ),
        "limitations": (
            "IMPORTANT: RetailPulse provides retail sales-demand analytics only. It does NOT provide medical, clinical, "
            "prescribing, or regulatory compliance advice, and cannot predict disease outbreaks or prescription policy changes."
        ),
    },
}


def generate_category_manual_pdf(category_key: str) -> bytes:
    """Generate a clean, beginner-friendly PDF manual for a retail category."""
    if category_key not in CATEGORY_MANUALS:
        raise ValueError(f"Unknown manual category: {category_key}")

    info = CATEGORY_MANUALS[category_key]
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, str(info["title"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "I", 11)
    pdf.set_text_color(80, 90, 105)
    pdf.cell(0, 7, str(info["subtitle"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    def _ascii(txt: str) -> str:
        return txt.replace("\u2014", "-").replace("\u2013", "-")

    def _section(heading: str, body: str | List[str]) -> None:
        pdf.set_x(pdf.l_margin)
        pdf.set_text_color(25, 35, 55)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, _ascii(heading), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(40, 45, 55)
        pdf.set_font("Helvetica", "", 10)
        if isinstance(body, list):
            for item in body:
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(0, 5.5, _ascii(f"- {item}"))
        else:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 5.5, _ascii(body))
        pdf.ln(3)

    _section("1. Required Excel / CSV Columns", info["required_columns"])
    _section("2. How to Prepare Your Sales Data", str(info["data_prep"]))
    _section("3. Available Business Metrics", str(info["metrics_available"]))
    _section("4. Prediction Parameters Used", str(info["prediction_params"]))
    _section("5. How to Interpret Forecasts", str(info["interpreting_forecasts"]))
    _section("6. Festival & Seasonal Demand Patterns", str(info["festival_patterns"]))
    _section("7. Practical Example", str(info["practical_example"]))
    _section("8. Limitations & Honest Disclaimers", str(info["limitations"]))

    pdf.ln(2)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "I", 8.5)
    pdf.set_text_color(110, 115, 125)
    pdf.multi_cell(
        0,
        4.5,
        "Generated by RetailPulse AI. All metrics and forecasts are calculated strictly from your own uploaded data. "
        "No forecasting system guarantees 100% accuracy.",
    )
    return bytes(pdf.output())
