"""Reads the table in credentials-inventory.md, for the two scripts that use it."""
import re

COLUMNS = ["name", "provider", "location", "issued", "expiry", "rotation_policy", "last_rotated"]
SEPARATOR = re.compile(r"\|(\s*:?-+:?\s*\|)+\s*$")


class InventoryError(Exception):
    """The table can't be read, which must never look like "nothing to report"."""


def split_row(line):
    line = line.strip()
    line = line.removeprefix("|")
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)]


def read_inventory(path):
    """The first table's rows as (line number, cells). Every row has all the columns."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as e:
        reason = getattr(e, "strerror", None) or "it isn't plain text"
        raise InventoryError(f"can't read {path}: {reason}") from None
    start = next((i for i, line in enumerate(lines) if SEPARATOR.match(line.strip())), None)
    if start is None:
        raise InventoryError(f"no table found in {path}")
    rows = []
    for number, line in enumerate(lines[start + 1:], start + 2):
        if not line.strip().startswith("|"):
            break
        cells = split_row(line)
        if len(cells) != len(COLUMNS):
            raise InventoryError(
                f"line {number} of {path} has {len(cells)} columns, not {len(COLUMNS)} (write a | inside a cell as \\|)")
        rows.append((number, cells))
    if not rows:
        raise InventoryError(f"the table in {path} has no rows")
    return rows
