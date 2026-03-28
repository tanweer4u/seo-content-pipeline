"""
One-time setup script: Creates the SEO Tracker sheet structure.
Run this ONCE before using main.py.

Usage:
    python setup_sheet.py
"""

import sys
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from config.settings import GOOGLE_SHEETS_ID
from src.google_auth import get_sheets_service
from src.logger import get_logger

logger = get_logger("setup")

SHEET_NAME = "SEO Tracker"
HEADERS = ["date", "keyword", "intent", "final_title", "doc_link", "status", "brief_summary"]


def setup_tracker_sheet():
    """Create the tracker sheet with headers if it doesn't exist."""
    service = get_sheets_service()

    # Get existing sheets
    spreadsheet = service.spreadsheets().get(spreadsheetId=GOOGLE_SHEETS_ID).execute()
    existing_sheets = [s["properties"]["title"] for s in spreadsheet.get("sheets", [])]

    if SHEET_NAME not in existing_sheets:
        # Create the sheet tab
        service.spreadsheets().batchUpdate(
            spreadsheetId=GOOGLE_SHEETS_ID,
            body={
                "requests": [{
                    "addSheet": {
                        "properties": {
                            "title": SHEET_NAME,
                            "gridProperties": {"rowCount": 1000, "columnCount": 10},
                        }
                    }
                }]
            }
        ).execute()
        print(f"Created sheet tab: '{SHEET_NAME}'")
    else:
        print(f"Sheet tab '{SHEET_NAME}' already exists.")

    # Check if headers exist
    result = service.spreadsheets().values().get(
        spreadsheetId=GOOGLE_SHEETS_ID,
        range=f"{SHEET_NAME}!A1:G1"
    ).execute()

    existing_headers = result.get("values", [[]])[0]

    if existing_headers != HEADERS:
        # Write headers
        service.spreadsheets().values().update(
            spreadsheetId=GOOGLE_SHEETS_ID,
            range=f"{SHEET_NAME}!A1:G1",
            valueInputOption="RAW",
            body={"values": [HEADERS]},
        ).execute()
        print(f"Headers written: {HEADERS}")
    else:
        print("Headers already correct.")

    # Format header row (bold)
    sheet_id = next(
        s["properties"]["sheetId"]
        for s in spreadsheet.get("sheets", [])
        if s["properties"]["title"] == SHEET_NAME
    ) if SHEET_NAME in existing_sheets else 0

    try:
        service.spreadsheets().batchUpdate(
            spreadsheetId=GOOGLE_SHEETS_ID,
            body={
                "requests": [
                    {
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_id,
                                "startRowIndex": 0,
                                "endRowIndex": 1,
                                "startColumnIndex": 0,
                                "endColumnIndex": 7,
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "textFormat": {"bold": True},
                                    "backgroundColor": {"red": 0.2, "green": 0.5, "blue": 0.8},
                                }
                            },
                            "fields": "userEnteredFormat(textFormat,backgroundColor)",
                        }
                    },
                    {
                        "autoResizeDimensions": {
                            "dimensions": {
                                "sheetId": sheet_id,
                                "dimension": "COLUMNS",
                                "startIndex": 0,
                                "endIndex": 7,
                            }
                        }
                    }
                ]
            }
        ).execute()
        print("Header row formatted (bold + colored).")
    except Exception as e:
        logger.warning(f"Could not format headers: {e}")

    sheet_url = f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEETS_ID}/edit"
    print(f"\nSetup complete! Tracker sheet ready at:\n{sheet_url}\n")


if __name__ == "__main__":
    if GOOGLE_SHEETS_ID in ("YOUR_SHEET_ID_HERE", ""):
        print("ERROR: Set GOOGLE_SHEETS_ID in config/settings.py first.")
        sys.exit(1)

    print("Setting up SEO Tracker sheet...")
    setup_tracker_sheet()
