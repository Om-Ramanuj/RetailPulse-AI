from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import holidays as pyholidays
import pandas as pd
from sqlalchemy.orm import Session

from app.models.entities import PublicCalendarEvent, RetailerSettings
from app.services.analytics import load_sales_df

COUNTRY_ALIASES: Dict[str, str] = {
    "india": "IN",
    "in": "IN",
    "ind": "IN",
    "united kingdom": "GB",
    "uk": "GB",
    "gb": "GB",
    "great britain": "GB",
    "england": "GB",
    "united states": "US",
    "usa": "US",
    "us": "US",
    "canada": "CA",
    "ca": "CA",
    "australia": "AU",
    "au": "AU",
    "united arab emirates": "AE",
    "uae": "AE",
    "ae": "AE",
    "singapore": "SG",
    "sg": "SG",
    "germany": "DE",
    "de": "DE",
    "france": "FR",
    "fr": "FR",
    "japan": "JP",
    "jp": "JP",
}

REGION_ALIASES: Dict[Tuple[str, str], str] = {
    ("IN", "gujarat"): "GJ",
    ("IN", "maharashtra"): "MH",
    ("IN", "karnataka"): "KA",
    ("IN", "tamil nadu"): "TN",
    ("IN", "delhi"): "DL",
    ("IN", "rajasthan"): "RJ",
    ("IN", "west bengal"): "WB",
    ("IN", "uttar pradesh"): "UP",
    ("GB", "england"): "ENG",
    ("GB", "scotland"): "SCT",
    ("GB", "wales"): "WLS",
}

# Variable / seasonal cultural & shopping events supplementing statutory holidays
CURATED_SEASONAL_EVENTS: List[Dict[str, Any]] = [
    {"country": "IN", "region": "GJ", "month": 1, "day": 14, "title": "Uttarayan (Makar Sankranti)", "type": "regional_festival", "variable": False},
    {"country": "IN", "region": "", "month": 11, "day": 1, "title": "Diwali Shopping Season", "type": "religious_festival", "variable": True},
    {"country": "IN", "region": "", "month": 10, "day": 15, "title": "Navratri Festival Period", "type": "cultural_festival", "variable": True},
    {"country": "ALL", "region": "", "month": 12, "day": 25, "title": "Christmas", "type": "religious_festival", "variable": False},
    {"country": "ALL", "region": "", "month": 11, "day": 25, "title": "Black Friday / Late-Nov Shopping Peak", "type": "seasonal_shopping", "variable": True},
    {"country": "ALL", "region": "", "month": 1, "day": 1, "title": "New Year's Day", "type": "public_holiday", "variable": False},
]


def resolve_country_and_region(country: str, region: str) -> Tuple[Optional[str], Optional[str]]:
    c_clean = (country or "").strip().lower()
    r_clean = (region or "").strip().lower()
    c_code = COUNTRY_ALIASES.get(c_clean)
    if not c_code and len(c_clean) == 2 and c_clean.isalpha():
        c_code = c_clean.upper()
    if not c_code:
        return None, None
    subdiv = REGION_ALIASES.get((c_code, r_clean))
    if not subdiv and r_clean and len(r_clean) <= 4:
        subdiv = r_clean.upper()
    return c_code, subdiv


def get_public_calendar_for_location(
    db: Session,
    country: str,
    region: str = "",
    city: str = "",
    timezone_name: str = "UTC",
    years: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Load national, regional, and cultural events for the configured location."""
    now_utc = datetime.now(timezone.utc)
    if not years:
        cur_yr = now_utc.year
        years = [cur_yr - 1, cur_yr, cur_yr + 1]

    c_code, subdiv = resolve_country_and_region(country, region)
    events: List[Dict[str, Any]] = []
    sources: List[str] = []
    fallback_warning: Optional[str] = None

    if not c_code:
        fallback_warning = (
            f"Reliable public holiday data is unavailable for country '{country or 'Unset'}'. "
            "Configure a supported country in Store Settings or add custom store events manually."
        )
    else:
        try:
            cal = pyholidays.country_holidays(c_code, subdiv=subdiv, years=years)
            sources.append(f"python-holidays ({c_code}{f'-{subdiv}' if subdiv else ''}, v{pyholidays.__version__})")
            for dt_val, name in sorted(cal.items()):
                ev_type = "regional_holiday" if subdiv else "public_holiday"
                events.append({
                    "event_date": str(dt_val),
                    "title": str(name),
                    "event_type": ev_type,
                    "country_code": c_code,
                    "region_code": subdiv or "",
                    "city": city,
                    "source_name": sources[0],
                    "is_variable_date": False,
                })
        except Exception:
            try:
                cal = pyholidays.country_holidays(c_code, years=years)
                sources.append(f"python-holidays ({c_code}, national)")
                for dt_val, name in sorted(cal.items()):
                    events.append({
                        "event_date": str(dt_val),
                        "title": str(name),
                        "event_type": "public_holiday",
                        "country_code": c_code,
                        "region_code": "",
                        "city": city,
                        "source_name": sources[0],
                        "is_variable_date": False,
                    })
                fallback_warning = f"Regional subdivision '{region}' not found; showing national holidays for {c_code}."
            except Exception:
                fallback_warning = f"Could not load public holidays for '{country}'. Add local events manually."

    # Add curated cultural/seasonal events if not already covered by same-date holiday
    existing_keys = {(e["event_date"], e["title"].lower()) for e in events}
    for yr in years:
        for item in CURATED_SEASONAL_EVENTS:
            if item["country"] not in ("ALL", c_code):
                continue
            if item["region"] and subdiv and item["region"] != subdiv:
                continue
            if item["region"] and not subdiv:
                continue
            d_str = str(date(yr, item["month"], item["day"]))
            if (d_str, item["title"].lower()) not in existing_keys:
                events.append({
                    "event_date": d_str,
                    "title": item["title"],
                    "event_type": item["type"],
                    "country_code": c_code or "GLOBAL",
                    "region_code": item["region"],
                    "city": city,
                    "source_name": "RetailPulse Seasonal Reference",
                    "is_variable_date": item["variable"],
                })
    sources.append("RetailPulse Seasonal Reference")

    # Persist/refresh lightweight cache in public_calendar_events for current year
    if c_code and events:
        existing_db = {
            (str(r.event_date), r.title)
            for r in db.query(PublicCalendarEvent)
            .filter(PublicCalendarEvent.country_code == c_code)
            .all()
        }
        new_rows = []
        for ev in events:
            if (ev["event_date"], ev["title"]) not in existing_db:
                new_rows.append(
                    PublicCalendarEvent(
                        country_code=ev["country_code"],
                        region_code=ev["region_code"],
                        city=ev["city"],
                        event_date=date.fromisoformat(ev["event_date"]),
                        title=ev["title"][:160],
                        event_type=ev["event_type"],
                        source_name=ev["source_name"][:120],
                        source_updated_at=now_utc,
                        is_variable_date=ev["is_variable_date"],
                    )
                )
        if new_rows:
            db.bulk_save_objects(new_rows)
            db.commit()

    events.sort(key=lambda x: x["event_date"])
    return {
        "country": country,
        "country_code": c_code,
        "region": region,
        "region_code": subdiv,
        "city": city,
        "timezone_name": timezone_name,
        "sources": sources,
        "last_updated": now_utc.isoformat(),
        "fallback_warning": fallback_warning,
        "events": events,
    }


def analyze_festival_product_impact(
    db: Session,
    tenant_id: int = 1,
    branch_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Compare observed sales during historical festival/holiday windows vs normal days.

    Never assumes a festival boosts demand without historical evidence.
    """
    settings_row = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant_id).first()
    country = settings_row.country if settings_row else ""
    region = settings_row.region if settings_row else ""
    city = settings_row.city if settings_row else ""
    tz = settings_row.timezone_name if settings_row else "UTC"

    df = load_sales_df(db, include_returns=False, tenant_id=tenant_id, branch_id=branch_id)
    if df.empty:
        return {
            "has_data": False,
            "country": country,
            "region": region,
            "city": city,
            "insights": [],
            "note": "Upload and approve sales data to analyze historical festival impact.",
        }

    years = sorted({int(d.year) for d in df["transaction_date"].unique()})
    cal_data = get_public_calendar_for_location(db, country, region, city, tz, years=years)
    events = cal_data.get("events", [])
    if not events:
        return {
            "has_data": True,
            "country": country,
            "region": region,
            "city": city,
            "fallback_warning": cal_data.get("fallback_warning"),
            "insights": [],
            "note": "No public holidays or festival dates found for the configured location.",
        }

    # Build daily category & SKU averages
    daily_total = df.groupby("transaction_date", as_index=False)["quantity"].sum()
    overall_avg = float(daily_total["quantity"].mean()) or 1.0

    # Map each festival date (+/- 2 day shopping window)
    insights: List[Dict[str, Any]] = []
    seen_titles: set[str] = set()
    for ev in events:
        ev_d = date.fromisoformat(ev["event_date"])
        win_start = ev_d - timedelta(days=2)
        win_end = ev_d + timedelta(days=1)
        in_win = df.loc[(df["transaction_date"] >= win_start) & (df["transaction_date"] <= win_end)]
        out_win = df.loc[(df["transaction_date"] < win_start) | (df["transaction_date"] > win_end)]

        obs_win_days = int(in_win["transaction_date"].nunique()) if not in_win.empty else 0
        if obs_win_days == 0 or out_win.empty:
            if ev["title"] not in seen_titles:
                seen_titles.add(ev["title"])
                insights.append({
                    "festival": ev["title"],
                    "event_date": ev["event_date"],
                    "event_type": ev["event_type"],
                    "evidence_status": "unverified_hypothesis",
                    "observed_days": obs_win_days,
                    "lift_pct": None,
                    "top_affected_categories": [],
                    "explanation": f"No historical sales observed around {ev['title']} ({ev['event_date']}). Treated as an unverified hypothesis rather than a proven pattern.",
                })
            continue

        win_daily_avg = float(in_win.groupby("transaction_date")["quantity"].sum().mean())
        norm_daily_avg = float(out_win.groupby("transaction_date")["quantity"].sum().mean()) or overall_avg
        lift_pct = round((win_daily_avg - norm_daily_avg) / norm_daily_avg * 100.0, 1)

        # Category-level comparison
        cat_in = in_win.groupby("category")["quantity"].sum() / max(1, obs_win_days)
        obs_out_days = max(1, int(out_win["transaction_date"].nunique()))
        cat_out = out_win.groupby("category")["quantity"].sum() / obs_out_days
        cat_lifts = []
        for cat_name, w_avg in cat_in.items():
            n_avg = float(cat_out.get(cat_name, 0.0))
            if n_avg > 0:
                c_lift = round((float(w_avg) - n_avg) / n_avg * 100.0, 1)
                cat_lifts.append({"category": str(cat_name), "lift_pct": c_lift})
        cat_lifts.sort(key=lambda x: x["lift_pct"], reverse=True)

        evidence = "proven_pattern" if obs_win_days >= 2 else "limited_observation"
        direction = "higher" if lift_pct > 5 else ("lower" if lift_pct < -5 else "similar")
        insights.append({
            "festival": ev["title"],
            "event_date": ev["event_date"],
            "event_type": ev["event_type"],
            "evidence_status": evidence,
            "observed_days": obs_win_days,
            "lift_pct": lift_pct,
            "top_affected_categories": cat_lifts[:5],
            "explanation": (
                f"Observed {obs_win_days} day(s) around {ev['title']}: daily demand was {direction} "
                f"({lift_pct:+.1f}% vs normal days)."
            ),
        })

    return {
        "has_data": True,
        "country": country,
        "region": region,
        "city": city,
        "sources": cal_data.get("sources", []),
        "last_updated": cal_data.get("last_updated"),
        "fallback_warning": cal_data.get("fallback_warning"),
        "insights": insights[:30],
    }
