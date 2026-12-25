# Apps Script drift check

`check.sh [folder]` compares every Apps Script project under the folder (default `~/dev`) with its live version. It runs weekly. It never pushes or changes a project.

| Exit status | Meaning |
| --- | --- |
| 0 | all clear, and it says how many it checked |
| 1 | drift found; the diffs are in `~/oat-data/apps-script-drift-check/` |
| 2 | couldn't check, such as no network or an expired `clasp login` |

- If one project has drifted and another couldn't be checked, it says both and exits 1.
- Diffs hold code from the live project, so only you can read them. They aren't redacted.
- It compares the files on disk, committed or not. A file that is here but not live isn't reported.

Tests: `npm test -- tools/apps-script-drift-check`, with a stand-in for clasp.
