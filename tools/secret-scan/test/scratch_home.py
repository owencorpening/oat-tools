"""A made-up home folder and PATH for testing the scheduled checks.

The PATH holds only the ordinary commands the scripts use. The real gitleaks,
clasp and notify-send can't be reached; a test adds a stand-in or leaves one out.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMMANDS = ["bash", "basename", "cat", "chmod", "cp", "date", "diff", "dirname", "env", "find", "git", "grep",
            "head", "mkdir", "mktemp", "python3", "rm", "sed", "sleep", "timeout", "tr"]


class ScratchHome(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve() / "home"
        self.bin = Path(folder.name).resolve() / "bin"
        self.dev = self.home / "dev"
        self.dev.mkdir(parents=True)
        self.bin.mkdir()
        for command in COMMANDS:
            (self.bin / command).symlink_to(shutil.which(command))
        self.notes = self.home / "notifications"
        self.stand_in("notify-send", f'#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "{self.notes}"\n')

    def stand_in(self, name, script):
        path = self.bin / name
        path.write_text(script, encoding="utf-8")
        path.chmod(0o755)

    def run_it(self, script, *args, **env):
        command = [str(script)] if Path(script).suffix == ".sh" else [sys.executable, str(script)]
        return subprocess.run([*command, *map(str, args)], cwd=self.home, capture_output=True, text=True, timeout=60,
                              env={"HOME": str(self.home), "PATH": str(self.bin), "PYTHONDONTWRITEBYTECODE": "1", **env})

    def notified(self):
        return self.notes.read_text(encoding="utf-8") if self.notes.exists() else ""

    def everything_written(self, done):
        """All a run left behind: its output, notifications, reports and logs."""
        files = [p.read_text(encoding="utf-8", errors="replace") for p in self.home.rglob("*")
                 if p.is_file() and self.dev not in p.parents]
        return "\n".join([done.stdout, done.stderr, *files])
