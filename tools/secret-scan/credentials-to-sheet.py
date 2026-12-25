#!/usr/bin/env python3
"""One-shot: render credentials-inventory.md's table into an existing
Google Sheet (created and shared with the service account by Owen —
bare service accounts under a personal Gmail project have no Drive
storage quota of their own, so they can write to a shared file but
can't create new ones). Uses the table-tools service account (Sheets +
Drive scopes already granted) rather than the oat-promote-tables
Worker, since the Worker unconditionally makes sheets public — wrong
for this data.

Exit status: 0 written, 2 not (or not completely) written.
"""
import re
import sys
from pathlib import Path

from inventory import InventoryError, read_inventory
from sheets_api import Sheet, SheetError

INVENTORY = Path.home() / "dev/oat-standards/credentials-inventory.md"
SA_FILE = Path.home() / "dev/oat-tools/credentials/service-account.json"
SPREADSHEET_ID = "1H6lDXDJ8tmF_VFmHK_HF1tP6ZJ4gVsK-1b-nnqrNtk4"

DEEP_WATER_BLUE = {"red": 0, "green": 0.3725, "blue": 0.4510}
WHITE = {"red": 1, "green": 1, "blue": 1}
ROW_TINT = {"red": 0.9412, "green": 0.9686, "blue": 0.9725}


HEADER = ["Name", "Provider", "Location", "Issued", "Expiry",
          "Rotation policy", "Last rotated"]
SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]


def strip_markdown(cell):
    return re.sub(r"[`*]", "", cell)


def populate():
    # Read before anything is sent, so a table that can't be read changes nothing.
    values = [HEADER] + [[strip_markdown(c) for c in cells] for _, cells in read_inventory(INVENTORY)]
    num_rows = len(values)
    num_cols = len(HEADER)
    end_col = chr(ord("A") + num_cols - 1)

    # Use the existing sheet (Owen created + shared it with the service
    # account as Editor); its first tab is the one to fill
    sheet = Sheet(SPREADSHEET_ID, SA_FILE, SCOPES)
    title, sheet_id = next(iter(sheet.tabs().items()))
    tab = "'" + title.replace("'", "''") + "'"

    a1_range = f"{tab}!A1:{end_col}{num_rows}"
    sheet.call("PUT", f"/values/{sheet.quote(a1_range)}",
               params={"valueInputOption": "RAW"},
               json={"range": a1_range, "majorDimension": "ROWS", "values": values})

    # Style: bold header, frozen row, alternating tint, autosize columns
    requests_body = [
        {"repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
            "cell": {"userEnteredFormat": {
                "backgroundColor": DEEP_WATER_BLUE,
                "textFormat": {"foregroundColor": WHITE, "bold": True},
            }},
            "fields": "userEnteredFormat(backgroundColor,textFormat)",
        }},
        {"updateSheetProperties": {
            "properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1}},
            "fields": "gridProperties.frozenRowCount",
        }},
        {"autoResizeDimensions": {
            "dimensions": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": 0, "endIndex": num_cols}
        }},
    ]
    for i in range(1, num_rows):
        if i % 2 == 0:
            requests_body.append({"repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": i, "endRowIndex": i + 1},
                "cell": {"userEnteredFormat": {"backgroundColor": ROW_TINT}},
                "fields": "userEnteredFormat.backgroundColor",
            }})
    sheet.call("POST", ":batchUpdate", json={"requests": requests_body})

    # A credential taken out of the inventory leaves its old row at the bottom.
    below = f"{tab}!A{num_rows + 1}:{end_col}"
    left = sum(any(row) for row in sheet.call("GET", f"/values/{sheet.quote(below)}").get("values", []))
    print(f"Populated {num_rows - 1} rows: https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit")
    if left:
        raise SheetError(f"{left} old row(s) are still in the Sheet from row {num_rows + 1} down. Delete them by hand")


def main():
    try:
        populate()
    except (InventoryError, SheetError) as e:
        print(f"Credentials to Sheet: NOT FINISHED: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
