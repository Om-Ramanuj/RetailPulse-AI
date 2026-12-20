"""Download the real historical UCI Online Retail II dataset (2009-2011).

Source: https://archive.ics.uci.edu/dataset/502/online+retail+ii
The dataset is stored in backend/data/ and kept strictly separate from live retailer uploads.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import requests

UCI_ZIP_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = DATA_DIR / "online_retail_ii.zip"
    xlsx_path = DATA_DIR / "online_retail_II.xlsx"

    if xlsx_path.exists():
        print(f"Dataset already present at: {xlsx_path}")
        return 0

    print("Downloading UCI Online Retail II dataset (~45 MB)...")
    try:
        with requests.get(UCI_ZIP_URL, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0))
            downloaded = 0
            with open(zip_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total:
                            pct = downloaded * 100 // total
                            print(f"\rProgress: {pct}% ({downloaded // 1024} KB)", end="", flush=True)
        print("\nExtracting archive...")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(DATA_DIR)
        print(f"Done! Extracted files into {DATA_DIR}")
        print(
            "NOTE: This is real historical retail data from Dec 2009 to Dec 2011. "
            "It is NOT current sales data and does not include purchase costs, stock levels, or footfall."
        )
        return 0
    except Exception as exc:
        print(f"\nERROR: Automatic download failed: {exc}", file=sys.stderr)
        print(
            "\nManual download instructions:\n"
            "1. Open https://archive.ics.uci.edu/dataset/502/online+retail+ii\n"
            "2. Click 'Download' and extract online_retail_II.xlsx\n"
            f"3. Place it at: {xlsx_path}\n"
            "4. Import it from Data Management -> Import UCI Historical Demo Dataset.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
