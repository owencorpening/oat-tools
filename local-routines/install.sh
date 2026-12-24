#!/usr/bin/env bash
# Copies the units to ~/.config/systemd/user and turns the timers on. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/systemd"
mkdir -p ~/.config/systemd/user
cp -- oat-*.service oat-*.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable oat-*.timer
systemctl --user restart oat-*.timer
systemctl --user list-timers 'oat-*' --no-pager
