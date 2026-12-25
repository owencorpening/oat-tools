#!/usr/bin/env python3
"""One-shot: restructure the OAT Credentials Inventory sheet from a flat
insertion-order tab into a canonical 'All' tab plus three read-only,
formula-driven views (By Location, By Provider, By Rotation Urgency).
Adds parsed helper columns (H:L) on 'All' so the Urgency view can sort
on real values instead of re-parsing free-text cells in a formula.

Exit status: 0 done, 2 not (or not completely) done.
"""
import sys
from pathlib import Path

from sheets_api import Sheet, SheetError

SPREADSHEET_ID = "1H6lDXDJ8tmF_VFmHK_HF1tP6ZJ4gVsK-1b-nnqrNtk4"
SA_FILE = Path.home() / "dev/oat-tools/credentials/service-account.json"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
NEW_TABS = ["By Location", "By Provider", "By Rotation Urgency"]

DEEP_WATER_BLUE = {"red": 0, "green": 0.3725, "blue": 0.4510}
WHITE = {"red": 1, "green": 1, "blue": 1}
BAND_TINT = {"red": 0.9412, "green": 0.9686, "blue": 0.9725}


def header_row_csv():
    cols = ["Name", "Provider", "Location", "Issued", "Expiry", "Rotation policy", "Last rotated"]
    return ",".join(f'"{c}"' for c in cols)


def look(sheet):
    """The number of the last row with data. Stops before anything is changed if this can't work."""
    tabs = sheet.tabs()
    there = [name for name in NEW_TABS if name in tabs]
    if there:
        raise SheetError(f"already organized: it has {', '.join(there)}. Delete those tabs first to do it again")
    title = next((name for name, sheet_id in tabs.items() if sheet_id == 0), None)
    if title is None:
        raise SheetError("the Sheet's original first tab is gone")
    column = "'" + title.replace("'", "''") + "'!A:A"
    last = len(sheet.call("GET", f"/values/{sheet.quote(column)}").get("values", []))
    if last < 2:
        raise SheetError(f"the tab {title} has no credentials in it. Run credentials-to-sheet.py first")
    return last


def organize(sheet, last_row):
    def write(a1_range, values):
        sheet.call("PUT", f"/values/{sheet.quote(a1_range)}", params={"valueInputOption": "USER_ENTERED"},
                   json={"range": a1_range, "majorDimension": "ROWS", "values": values})

    def batch_update(requests_body):
        return sheet.call("POST", ":batchUpdate", json={"requests": requests_body})

    # 1. Rename Sheet1 -> All
    batch_update([
        {"updateSheetProperties": {
            "properties": {"sheetId": 0, "title": "All"},
            "fields": "title",
        }}
    ])
    print("Renamed Sheet1 -> All")

    # 2. Helper columns H:L on All
    helper_headers = [["Policy Days (parsed)", "Last Rotated (parsed)", "Expiry (parsed)",
                        "Urgency Bucket", "Urgency Sort Value"]]
    write("All!H1:L1", helper_headers)

    formula_rows = []
    for row in range(2, last_row + 1):
        formula_rows.append([
            f'=IFERROR(VALUE(REGEXEXTRACT(F{row},"(\\d+)\\s*days?")),"")',
            f'=IFERROR(DATEVALUE(REGEXEXTRACT(G{row},"\\d{{4}}-\\d{{2}}-\\d{{2}}")),"")',
            f'=IFERROR(DATEVALUE(REGEXEXTRACT(E{row},"\\d{{4}}-\\d{{2}}-\\d{{2}}")),"")',
            f'=IF(J{row}<>"",1,IF(AND(H{row}<>"",I{row}<>"",(TODAY()-I{row})>H{row}),2,3))',
            f'=IF(K{row}=1,J{row},IF(K{row}=2,-((TODAY()-I{row})-H{row}),0))',
        ])
    write(f"All!H2:L{last_row}", formula_rows)
    print("Wrote helper columns H:L on All")

    # 3. Create the three derived sheets
    batch_update([{"addSheet": {"properties": {"title": name}}} for name in NEW_TABS])
    sheet_ids = {name: sheet_id for name, sheet_id in sheet.tabs().items() if name in NEW_TABS}
    if len(sheet_ids) != len(NEW_TABS):
        raise SheetError("the new tabs aren't there")
    print("Created tabs:", sheet_ids)

    # 4. Populate each with a header+SORT/QUERY array formula. Exactly one
    # outer {...} pair wraps "header row ; formula result" — Sheets array
    # literal syntax, rows separated by ";".
    hdr = header_row_csv()
    formulas = {
        "By Location": f'={{{hdr};SORT(All!A2:G{last_row},3,TRUE)}}',
        "By Provider": f'={{{hdr};SORT(All!A2:G{last_row},2,TRUE)}}',
        "By Rotation Urgency": (
            f'={{{hdr};QUERY(All!A2:L{last_row},'
            f'"select A,B,C,D,E,F,G order by K asc, L asc",0)}}'
        ),
    }
    for name, formula in formulas.items():
        write(f"'{name}'!A1", [[formula]])
    print("Wrote array formulas to derived tabs")

    # 5. Style: freeze header, bold header row on each new tab; banding on
    #    By Location / By Provider grouped by their sort column
    style_requests = []
    for name in NEW_TABS:
        sid = sheet_ids[name]
        style_requests += [
            {"updateSheetProperties": {
                "properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1}},
                "fields": "gridProperties.frozenRowCount",
            }},
            {"repeatCell": {
                "range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {"userEnteredFormat": {
                    "backgroundColor": DEEP_WATER_BLUE,
                    "textFormat": {"foregroundColor": WHITE, "bold": True},
                }},
                "fields": "userEnteredFormat(backgroundColor,textFormat)",
            }},
        ]

    # Group banding: By Location bands on column C, By Provider on column B
    band_specs = [("By Location", "C"), ("By Provider", "B")]
    for name, col in band_specs:
        sid = sheet_ids[name]
        style_requests.append({
            "addConditionalFormatRule": {
                "rule": {
                    "ranges": [{"sheetId": sid, "startRowIndex": 1, "endRowIndex": last_row,
                                "startColumnIndex": 0, "endColumnIndex": 7}],
                    "booleanRule": {
                        "condition": {
                            "type": "CUSTOM_FORMULA",
                            "values": [{"userEnteredValue": f'=ISEVEN(COUNTUNIQUE(${col}$2:${col}2))'}],
                        },
                        "format": {"backgroundColor": BAND_TINT},
                    },
                },
                "index": 0,
            }
        })

    batch_update(style_requests)
    print("Applied styling + banding")

    print(f"\nDone: https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit")


def main():
    started = False
    try:
        sheet = Sheet(SPREADSHEET_ID, SA_FILE, SCOPES)
        last_row = look(sheet)
        started = True
        organize(sheet, last_row)
    except SheetError as e:
        state = "STOPPED PARTWAY, so check the Sheet" if started else "NOTHING CHANGED"
        print(f"Organize credentials sheet: {state}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
