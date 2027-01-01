"""install.sh against a pretend systemctl and an empty home folder: no real timer is touched."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TIMERS = sorted(p.stem for p in (HERE / "systemd").glob("oat-*.timer"))
LISTED = "oat-reminder-linkedin-export"

# Answers is-enabled from $FAKE/states, as systemd does: a timer it has no state for is "disabled"
# once its file is in place, "not-found" before. Logs every other call.
FAKE = """#!/usr/bin/env bash
[[ $1 == --user ]] || exit 9
shift
if [[ $1 == is-enabled ]]; then
  state=$(sed -n "s/^$2=//p" "$FAKE/states")
  if [[ -z $state ]]; then
    state=not-found
    [[ -e $HOME/.config/systemd/user/$2 ]] && state=disabled
  fi
  echo "$state"
  [[ $state == enabled ]]
  exit
fi
echo "$*" >> "$FAKE/calls"
"""


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fake, self.home = Path(tmp.name, "fake"), Path(tmp.name, "home")
        self.fake.mkdir()
        self.home.mkdir()
        (self.fake / "systemctl").write_text(FAKE)
        (self.fake / "systemctl").chmod(0o755)

    def run_install(self, *args, **states):
        """states: oat_map="disabled" and so on. Returns (result, enabled names, restarted names)."""
        (self.fake / "states").write_text(
            "".join(f"{k.replace('_', '-')}.timer={v}\n" for k, v in states.items()))
        (self.fake / "calls").write_text("")
        env = {"HOME": str(self.home), "FAKE": str(self.fake), "PATH": f"{self.fake}:{os.environ['PATH']}"}
        r = subprocess.run(["bash", str(HERE / "install.sh"), *args], env=env, capture_output=True, text=True)
        calls = [line.split() for line in (self.fake / "calls").read_text().splitlines()]

        def names(verb):
            return sorted(n.removesuffix(".timer") for c in calls if c[0] == verb for n in c[1:])
        return r, names("enable"), names("restart")

    def installed(self, name):
        return (self.home / ".config/systemd/user" / f"{name}.timer").exists()

    def test_disabled_and_listed_timers_stay_off(self):
        r, enabled, restarted = self.run_install(oat_map="disabled", oat_hn_desk="enabled")
        self.assertEqual(r.returncode, 0, r.stderr)
        expected = [t for t in TIMERS if t not in ("oat-map", LISTED)]  # the rest are new or on
        self.assertEqual(enabled, expected)
        self.assertEqual(restarted, expected)
        self.assertIn("oat-map: left off (it was already off)", r.stdout)
        self.assertIn(f"{LISTED}: left off (it's in disabled.txt)", r.stdout)
        self.assertIn("oat-hn-desk: on (already on)", r.stdout)
        self.assertIn("oat-build-watch: on (new)", r.stdout)
        self.assertTrue(self.installed("oat-map") and self.installed(LISTED))  # files still updated

    def test_enable_flag_turns_on_only_the_named_timer(self):
        off = {t.replace("-", "_"): "disabled" for t in TIMERS}
        for name in (LISTED, "oat-map", "oat-map.timer"):
            r, enabled, restarted = self.run_install("--enable", name, **off)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(enabled, [name.removesuffix(".timer")])
            self.assertEqual(restarted, enabled)

    def test_all_off_enables_nothing(self):
        r, enabled, restarted = self.run_install(**{t.replace("-", "_"): "disabled" for t in TIMERS})
        self.assertEqual((r.returncode, enabled, restarted), (0, [], []), r.stderr)

    def test_listed_timer_turned_on_by_hand_stays_on(self):
        r, enabled, _ = self.run_install(**{LISTED.replace("-", "_"): "enabled"})
        self.assertIn(LISTED, enabled)
        self.assertIn(f"{LISTED}: on (already on)", r.stdout)

    def test_bad_name_or_unknown_state_changes_nothing(self):
        for args, states in ((("--enable", "oat-nope"), {}), (("--enable",), {}), ((), {"oat_map": "bad"})):
            r, enabled, _ = self.run_install(*args, **states)
            self.assertEqual((r.returncode, enabled), (1, []))
            self.assertFalse(self.installed("oat-map"))


if __name__ == "__main__":
    unittest.main()
