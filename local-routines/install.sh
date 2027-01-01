#!/usr/bin/env bash
# Copies the units to ~/.config/systemd/user and oat-backlog to ~/.local/bin, and turns on the
# timers that are new or already on. One that is off stays off, and so does a new one listed in
# disabled.txt, unless you pass --enable <name>. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/systemd"
units=~/.config/systemd/user

die() { echo "install.sh: $*" >&2; exit 1; }
has() { local want=$1 x; shift; for x in "$@"; do [[ $x == "$want" ]] && return 0; done; return 1; }

asked=()
while (($#)); do
  [[ $1 == --enable && -n ${2:-} ]] || die "usage: ./install.sh [--enable <name>]..."
  asked+=("${2%.timer}"); shift 2
done
mapfile -t listed < <(sed -E 's/#.*//; s/[[:space:]]//g; s/\.timer$//; /^$/d' ../disabled.txt)
[[ -r ../disabled.txt ]] || die "can't read disabled.txt"
for name in "${asked[@]}" "${listed[@]}"; do
  [[ $name == oat-* && -f $name.timer ]] || die "no timer called $name in systemd/"
done

# Decide before copying: once its file is there, a new timer reads as "disabled" too.
on=()
lines=()
for file in oat-*.timer; do
  name=${file%.timer}
  state=$(systemctl --user is-enabled "$file" 2>/dev/null) || true
  [[ -n $state || -e $units/$file ]] || state=not-found
  case $state in
    enabled | enabled-runtime) turn=on why="already on" ;;
    disabled | masked | masked-runtime) turn=off why="it was already off" ;;
    not-found) turn=on why="new" ;;
    *) die "can't tell whether $name is on (systemctl said '$state'); nothing was changed" ;;
  esac
  if [[ $why != "already on" ]] && has "$name" "${listed[@]}"; then
    turn=off why="it's in disabled.txt"
  fi
  if [[ $turn == off ]] && has "$name" "${asked[@]}"; then
    turn=on why="you passed --enable"
  fi
  if [[ $turn == on ]]; then
    on+=("$file")
    lines+=("$name: on ($why)")
  else
    lines+=("$name: left off ($why). To turn it on: ./install.sh --enable $name")
  fi
done

mkdir -p "$units" ~/.local/bin
cp -- oat-*.service oat-*.timer "$units/"
install -m 755 ../bin/oat-backlog ~/.local/bin/oat-backlog
systemctl --user daemon-reload
if ((${#on[@]})); then
  systemctl --user enable "${on[@]}"
  systemctl --user restart "${on[@]}"
fi
printf '%s\n' "${lines[@]}"
systemctl --user list-timers 'oat-*' --no-pager
