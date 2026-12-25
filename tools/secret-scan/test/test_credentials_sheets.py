"""credentials-to-sheet.py and organize-creds-sheet.py against a made-up Google."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from scratch_home import ScratchHome  # noqa: E402

FILL, ORGANIZE = HERE.parent / "credentials-to-sheet.py", HERE.parent / "organize-creds-sheet.py"
TOKEN = "made-up-access-token"
KEY_TEXT = "made-up-private-key"

GOOGLE = {
    "google/__init__.py": "", "google/auth/__init__.py": "", "google/auth/transport/__init__.py": "", "google/oauth2/__init__.py": "",
    "google/auth/exceptions.py": "class GoogleAuthError(Exception): pass\nclass TransportError(GoogleAuthError): pass\nclass RefreshError(GoogleAuthError): pass\n",
    "google/auth/transport/requests.py": "class Request: pass\n",
    "google/oauth2/service_account.py": f'''
import os
from google.auth.exceptions import RefreshError, TransportError
class Credentials:
    @classmethod
    def from_service_account_file(cls, path, scopes):
        text = open(path).read()
        if "broken" in text: raise ValueError("bad key: " + text)
        return cls()
    def refresh(self, request):
        if os.environ.get("FAKE") == "expired": raise RefreshError("invalid_grant: Invalid JWT Signature.")
        if os.environ.get("FAKE") == "offline": raise TransportError("no route")
        self.token = "{TOKEN}"
''',
    # A tiny spreadsheet kept in sheet.json, with a log of the calls.
    "requests.py": f'''
import json, os, re, types
from urllib.parse import quote, unquote
class exceptions:
    class RequestException(Exception): pass
    class ConnectionError(RequestException): pass
utils = types.SimpleNamespace(quote=quote)
STORE = os.environ["HOME"] + "/sheet.json"
class Answer:
    def __init__(self, status, value): self.status_code, self.ok, self.value = status, status < 400, value
    def json(self):
        if isinstance(self.value, str): raise ValueError("not JSON")
        return self.value
def request(method, url, headers, timeout, params=None, json=None):
    import json as j
    assert headers["Authorization"] == "Bearer {TOKEN}" and timeout
    book = j.load(open(STORE)); fake = os.environ.get("FAKE", ""); path = unquote(url.split("/spreadsheets/")[1].partition("/")[2] or url.rpartition("/")[2])
    book["calls"].append([method, path, json]); n = len(book["calls"])
    def done(status, value):
        j.dump(book, open(STORE, "w")); return Answer(status, value)
    if fake == f"drop-{{n}}": j.dump(book, open(STORE, "w")); raise exceptions.ConnectionError("Bearer {TOKEN}")
    if fake == f"denied-{{n}}": return done(403, {{"error": {{"message": "The caller {TOKEN} does not have permission"}}}})
    if fake == f"html-{{n}}": return done(200, "<html>")
    if fake == f"odd-{{n}}": return done(200, {{"hello": 1}})
    if method == "GET" and not path.startswith("values/"):
        return done(200, {{"sheets": [{{"properties": {{"title": t, "sheetId": i}}}} for t, i in book["tabs"].items()]}})
    if method == "GET":
        first = int((re.search(r"!A(\\d+)", path) or [0, 1])[1])
        rows = book["rows"][first - 1:]
        return done(200, {{"values": rows}} if rows else {{}})
    if method == "PUT":
        if params["valueInputOption"] == "RAW": book["rows"][:len(json["values"])] = json["values"]
        return done(200, {{}})
    for r in json["requests"]:
        if "addSheet" in r: book["tabs"][r["addSheet"]["properties"]["title"]] = 100 + len(book["tabs"])
        if "title" in r.get("updateSheetProperties", {{}}).get("properties", {{}}):
            book["tabs"] = {{"All": 0, **{{t: i for t, i in book["tabs"].items() if i}}}}
    return done(200, {{"replies": []}})
''',
}
INVENTORY = """# Inventory

| Name | Provider | Location | Issued | Expiry | Rotation policy | Last rotated |
|------|------|------|------|------|------|------|
| `one` | Shop | ~/a | 2026-01-01 | none | **90 days** | 2026-12-01 |
| two | Bank | ~/b | 2026-01-01 | none | N/A | n/a |
"""


class Sheets(ScratchHome):
    def setUp(self):
        super().setUp()
        self.google = self.home / "google-stand-in"
        for name, code in GOOGLE.items():
            (self.google / name).parent.mkdir(parents=True, exist_ok=True)
            (self.google / name).write_text(code)
        self.key = self.dev / "oat-tools/credentials/service-account.json"
        self.key.parent.mkdir(parents=True)
        self.key.write_text(KEY_TEXT)
        self.ledger = self.dev / "oat-standards/credentials-inventory.md"
        self.ledger.parent.mkdir()
        self.ledger.write_text(INVENTORY)
        self.book(tabs={"Sheet1": 0}, rows=[])

    def book(self, **changes):
        path = self.home / "sheet.json"
        book = {**(json.loads(path.read_text()) if path.exists() else {}), "calls": [], **changes}
        path.write_text(json.dumps(book))

    def after(self):
        return json.loads((self.home / "sheet.json").read_text())

    def go(self, script, fake=""):
        done = self.run_it(script, PYTHONPATH=str(self.google), FAKE=fake)
        self.assertNotIn("Traceback", done.stderr)
        for secret in (TOKEN, KEY_TEXT):
            self.assertNotIn(secret, done.stdout + done.stderr)
        return done

    def changes(self):
        return [c for c in self.after()["calls"] if c[0] != "GET"]

    def test_fills_the_sheet(self):
        done = self.go(FILL)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("Populated 2 rows", done.stdout)
        rows = self.after()["rows"]
        self.assertEqual([r[0] for r in rows], ["Name", "one", "two"])
        self.assertEqual(rows[1][5], "90 days")

    def test_old_rows_left_in_the_sheet_are_said(self):
        self.book(rows=[["Name"], ["one"], ["two"], ["retired"]])
        done = self.go(FILL)
        self.assertEqual(done.returncode, 2)
        self.assertIn("1 old row(s) are still in the Sheet from row 4", done.stderr)

    def test_a_ledger_it_cannot_read_changes_nothing(self):
        self.ledger.write_text("# Inventory\n")
        self.assertEqual(self.go(FILL).returncode, 2)
        self.assertEqual(self.after()["calls"], [])

    def test_organizes_every_row_there_is(self):
        self.book(rows=[["Name"]] + [[f"key {n}"] for n in range(30)])
        done = self.go(ORGANIZE)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(list(self.after()["tabs"]), ["All", "By Location", "By Provider", "By Rotation Urgency"])
        written = {path: body for method, path, body in self.changes() if method == "PUT"}
        self.assertEqual(len(written["values/All!H2:L31"]["values"]), 30)
        for tab, columns in (("By Location", "A2:G31"), ("By Provider", "A2:G31"), ("By Rotation Urgency", "A2:L31")):
            self.assertIn(columns, written[f"values/'{tab}'!A1"]["values"][0][0])

    def test_organizing_twice_or_an_empty_sheet_changes_nothing(self):
        self.assertIn("no credentials in it", self.go(ORGANIZE).stderr)
        self.book(tabs={"All": 0, "By Provider": 5}, rows=[["Name"], ["one"]])
        done = self.go(ORGANIZE)
        self.assertEqual(done.returncode, 2)
        self.assertIn("NOTHING CHANGED: already organized", done.stderr)
        self.assertEqual(self.changes(), [])

    def test_what_can_go_wrong_with_google(self):
        for script in (FILL, ORGANIZE):
            for fake, says in [("expired", "refused the service account's sign-in"), ("offline", "can't reach Google"),
                               ("drop-1", "can't reach Google Sheets"), ("denied-1", "answered 403"),
                               ("html-1", "can't be read"), ("odd-1", "can't be read")]:
                with self.subTest(script=script.name, fake=fake):
                    self.book(tabs={"Sheet1": 0}, rows=[["Name"], ["one"]])
                    done = self.go(script, fake)
                    self.assertEqual((done.returncode, done.stdout), (2, ""))
                    self.assertIn(says, done.stderr)
                    self.assertEqual(self.changes(), [])

    def test_stopping_partway_is_said(self):
        self.book(rows=[["Name"], ["one"]])
        done = self.go(ORGANIZE, "drop-5")
        self.assertEqual(done.returncode, 2)
        self.assertIn("STOPPED PARTWAY", done.stderr)
        self.book()  # starts counting the calls again
        self.assertEqual(self.go(FILL, "denied-2").returncode, 2)

    def test_the_key_file(self):
        for script in (FILL, ORGANIZE):
            self.key.write_text("broken " + KEY_TEXT)
            self.assertIn("isn't a service account key", self.go(script).stderr)
            self.key.unlink()
            done = self.go(script)
            self.assertEqual(done.returncode, 2)
            self.assertIn("can't read the service account key", done.stderr)

    def test_the_google_package_is_missing(self):
        (self.google / "requests.py").write_text("raise ModuleNotFoundError('no', name='requests')")
        for script in (FILL, ORGANIZE):
            done = self.go(script)
            self.assertEqual(done.returncode, 2)
            self.assertIn("requests isn't installed", done.stderr)


if __name__ == "__main__":
    unittest.main()
