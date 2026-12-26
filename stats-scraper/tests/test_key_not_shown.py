#!/usr/bin/env python3
"""A stored key with a line break in it (a paste that went wrong) must not
end up in an error message: http.client's own message has the whole header in
it, and these scripts print it and save it for the dashboard.

Nothing is sent: a bad header is refused before anything leaves, and every
address is a closed port on this computer.

Run: python3 -m unittest tests.test_key_not_shown (in stats-scraper/)."""
import importlib
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
CLOSED = "http://127.0.0.1:1"
BAD = "made-up-first-half\nmade-up-second-half"
CALLS = {"goatcounter_recent": lambda m: m.fetch(BAD, "a", "b"), "goatcounter_refs": lambda m: m.get(BAD, "/x", {}),
         "kit_stats": lambda m: m.get(BAD, "/x", {}), "stripe_stats": lambda m: m.get(BAD, "/x", {}),
         "bmc_stats": lambda m: m.get(BAD)}


class KeyNotShown(unittest.TestCase):
    def test_a_key_with_a_line_break(self):
        for name, call in CALLS.items():
            with self.subTest(script=name):
                m = importlib.import_module(name)
                address = "API" if hasattr(m, "API") else "WORKER"
                with mock.patch.object(m, address, CLOSED), self.assertRaises(Exception) as caught:
                    call(m)
                self.assertNotIn("made-up", str(caught.exception))
                self.assertIn("store it again", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
