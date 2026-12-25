"""Talks to Google Sheets as the service account, for the two one-shot sheet scripts.

Everything that can go wrong comes out as SheetError with one line for the user.
The access token is never part of it.
"""
TIMEOUT_SECONDS = 30


class SheetError(Exception):
    """The Sheet could not be read or written."""


class Sheet:
    def __init__(self, spreadsheet_id, key_file, scopes):
        try:
            import google.auth.exceptions
            import google.auth.transport.requests
            import requests
            from google.oauth2 import service_account
        except ImportError as e:
            raise SheetError(f"the Python package {e.name} isn't installed (needs requests and google-auth)") from None
        self._requests = requests
        self._url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}"
        try:
            creds = service_account.Credentials.from_service_account_file(str(key_file), scopes=scopes)
        except OSError as e:
            raise SheetError(f"can't read the service account key {key_file}: {e.strerror}") from None
        except ValueError:  # its text could quote the key
            raise SheetError(f"{key_file} isn't a service account key") from None
        try:
            creds.refresh(google.auth.transport.requests.Request())
        except google.auth.exceptions.TransportError:
            raise SheetError("can't reach Google to sign in (no network?)") from None
        except google.auth.exceptions.GoogleAuthError:
            raise SheetError("Google refused the service account's sign-in: its key has expired or was deleted") from None
        self._token = creds.token

    def call(self, method, path="", **kwargs):
        """The JSON answer. ``path`` follows the spreadsheet's address."""
        headers = {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}
        try:
            r = self._requests.request(method, self._url + path, headers=headers, timeout=TIMEOUT_SECONDS, **kwargs)
        except self._requests.exceptions.RequestException as e:
            raise SheetError(f"can't reach Google Sheets ({type(e).__name__})") from None
        try:
            answer = r.json()
        except ValueError:
            answer = None
        if not r.ok:
            error = answer.get("error") if isinstance(answer, dict) else None
            said = str(error.get("message", "")) if isinstance(error, dict) else ""
            said = said.replace(self._token, "[token]")[:300]
            raise SheetError(f"Google Sheets answered {r.status_code}" + (f": {said}" if said else ""))
        if not isinstance(answer, dict):
            raise SheetError("Google Sheets sent an answer that can't be read")
        return answer

    def tabs(self):
        """{title: sheetId}, in order."""
        try:
            tabs = {s["properties"]["title"]: s["properties"]["sheetId"] for s in self.call("GET")["sheets"]}
        except (KeyError, TypeError):
            tabs = {}
        if not tabs:
            raise SheetError("Google Sheets sent an answer that can't be read (no tabs in it)")
        return tabs

    def quote(self, a1_range):
        return self._requests.utils.quote(a1_range, safe="")
