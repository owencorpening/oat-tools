# Secret scan and credential checks

| Script | What it does | When |
| --- | --- | --- |
| `secret-scan.sh` | looks for secrets in the whole history of each of my repos in `~/dev`, with gitleaks | weekly |
| `credential-lifecycle-check.py` | flags credentials in `credentials-inventory.md` that are expiring, overdue for rotation or missing data | weekly |
| `credentials-to-sheet.py` | copies the inventory to its Google Sheet | by hand |
| `organize-creds-sheet.py` | adds the views to that Sheet, once | by hand |

## Exit status

| Status | Weekly checks | Sheet scripts |
| --- | --- | --- |
| 0 | all clear, and it says how many it checked | done |
| 1 | something found | |
| 2 | couldn't check, and it says what and why | not finished, and it says whether anything changed |

If a scan finds a leak in one repo and can't check another, it says both and exits 1.
Any status but 0 also sets off the timers' `notify-failure` unit.

## Secret scan

- It covers the repos in `~/dev` whose `origin` is on `github.com/owencorpening`. Each other folder gets a `SKIPPED` line in the output (`journalctl --user -u secret-scan.service`), with the reason. A repo with no `origin` is skipped too.
- Worktrees get no line: their history is scanned in the repo they came from.
- Findings are redacted by gitleaks, in the reports too (`~/oat-data/secret-scan/`).
- `baselines/<repo>.json` is a gitleaks report of findings already dealt with. It hides only those.
- gitleaks exits 0 and says "no leaks found" when it can't read a repo's history or its baseline. The script reads its log and reports that as "could not check".

## Inventory

Dates are `YYYY-MM-DD`. An expiry can also be `none`, `N/A`, or say it is `rolling`.
A rotation policy is a number of days or `N/A`. Anything else is flagged.
A row with the wrong number of columns stops the check: write a `|` inside a cell as `\|`.

## Tests

`npm test -- tools/secret-scan`. They use made-up repos and stand-ins. With gitleaks installed, they also run it on repos made for the test.
