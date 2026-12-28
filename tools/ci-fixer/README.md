# CI fixer

When a workflow fails on a watched branch, find out whether a commit broke it.
If so, fix it straight on the branch, or revert the commit if there's no
verified fix. Either way, open an issue saying what happened.

- `.github/workflows/ci-fixer.yml` (in this repo): the reusable workflow.
- Each watched repo has its own small `.github/workflows/fix-failed-build.yml`
  that calls it when one of the repo's workflows fails. `install-callers.sh`
  writes those files.
- `set-claude-token.sh` stores the `CLAUDE_CODE_OAUTH_TOKEN` secret (from
  `claude setup-token`, Owen's subscription) in each repo.

## What it does

0. **Branch check** (a small `branch` job in `ci-fixer.yml`). If the failed
   run's branch no longer exists, for instance a PR merged and its branch
   deleted right after its CI failed, the fixer stops and the run passes,
   with one line in the summary. Before this check, such runs failed at the
   checkout and sent a failure email (riffkit, 2026-11-30).
1. **Triage** (`triage.sh`, plain git, no AI). Skips runs on other branches
   (the watched branch is the default branch, or the Pages source branch for
   a Pages build) and runs that a later run, or a re-run of the same run,
   already fixed. A run whose failed jobs never got a runner (GitHub
   capacity: conclusion `cancelled` or `failure` with `runner_id` 0 and no
   steps, "The job was not acquired by Runner") is **infra**: apply re-runs
   the failed jobs once (only on the run's first attempt) and changes
   nothing else, with no issue and no Claude. Otherwise it compares the
   failed commit with the last commit that passed the same workflow, before
   the failure:
   - same commit, never passed, rewritten history, or only bot commits since:
     **diagnose** (not a regression: a service, a token, a flaky test)
   - GitHub won't say whether the workflow has passed since, or lists no failed
     job for the run: **diagnose**
   - commits by a person since: **fix**, with those commits as suspects
   - the failing commit is the fixer's own fix: **revert-fix**
   - every failed job that ran is on an OS listed in the repo's Actions
     variable `CI_FIXER_REPORT_ONLY_OS` (comma-separated, e.g.
     `windows,macos`; matched against the job's runner labels and name):
     **diagnose**. For a repo that has just started testing on an OS: the
     fixer reports those failures but never fixes or reverts them. Set it
     with `gh variable set CI_FIXER_REPORT_ONLY_OS -R OWNER/REPO -b windows,macos`;
     delete it to let the fixer act on them. Only `windows`, `macos`, `linux`
     and `ubuntu` count (GitHub's own Linux runners are labelled `ubuntu`);
     any other word is ignored, with a note. If the variable can't be read,
     there's no list, and the triage says so.
2. **Claude Code** runs on the runner with only the Claude token: no GitHub
   token and no push credentials. In fix mode it reproduces the failure, makes
   the smallest fix, re-runs the failing commands until they pass and writes
   `result.json` (`prompt-fix.md`). In diagnose mode it changes nothing
   (`prompt-diagnose.md`).
3. **Apply** (`apply.sh`):
   - a verified fix that changes 20 files or fewer and nothing under
     `.github/` is committed (trailers `CI-fixer: fix` and
     `CI-fixer-suspects:`) and pushed straight to the branch;
   - a `not_regression` verdict (Claude ran the job on the current code and
     the suspects aren't at fault: a flake, a service, a token) changes
     nothing and opens a diagnosis issue, as diagnose mode does;
   - no failed job left a log (triage's `logs=none`) and there's no verified
     fix: nothing is reverted and an issue says why. With no log there's
     nothing to tie the failure to the suspects (2026-12-01: an empty log and
     `cannot_fix` reverted riffkit's PR #21 as 1448d17);
   - Claude blames only commits that aren't suspects: nothing is reverted and
     an issue says so. If it names some suspects too, only those count;
   - otherwise the offending commits are reverted in one commit
     (`CI-fixer: revert`) and pushed, unless the workflow has passed since
     (a re-run of the failed run, or a later run) or GitHub won't say whether
     it has: then nothing is reverted and the issue says so;
   - then it re-runs the workflow (`workflow_dispatch`) or requests a Pages
     build, because pushes made with the workflow token don't start CI;
   - and opens an issue labelled `ci-fixer` (or comments on the open one with
     the same title).
   A merge commit among them stands for the suspects it brought in.
   If the re-run of a fix fails, the next fixer run reverts the fix and the
   commits it fixed. It never acts on its own revert, so it can't loop.

## Limits

- Pushes use the workflow's own token, which GitHub doesn't allow to change
  files under `.github/workflows/`. So a regression in a workflow file can't
  be fixed or reverted by the fixer: it opens a "couldn't fix or revert"
  issue instead.
- A Pages (Jekyll) build can't be run on the runner. Claude fixes it from the
  log's error, file and line, and the Pages re-run is the check.

## Adding a repo

    tools/ci-fixer/set-claude-token.sh <repo>
    tools/ci-fixer/install-callers.sh <repo>

Rerun `install-callers.sh` after adding or renaming a workflow in a repo.
oat-web is skipped: oat-content's publish job replaces its whole contents, so
a caller there would be wiped; oat-content has its own.
It replaces only a file it wrote itself, so the fixer or a hand-made workflow
at that path stays as it is. `--dry-run` prints the file and writes nothing.

Both scripts go on to the other repos when one fails, name the ones that
failed at the end and exit 1. Paste the token when asked: given on the command
line it is refused.
Workflows should have a `workflow_dispatch:` trigger, so the fixer can re-run
them to confirm a fix.

## Testing

`npm test -- tools/ci-fixer` runs `triage.sh` and `apply.sh` against made-up runs in a
temporary folder, with stand-ins for `gh`, `curl` and `sleep`: nothing
contacts GitHub. `install-callers.sh` and `set-claude-token.sh` are tested the
same way in `test/setup-scripts.test.js`, with a stand-in keyring too. The rest
of this section is for trying `triage.sh` and `apply.sh` by hand.

Triage against an old run:

    cd <clone of the repo>
    TRIAGE_IGNORE_LATER=1 REPO=owencorpening/<repo> RUN_ID=<id> CTX=/tmp/ctx \
      bash ~/dev/oat-tools/tools/ci-fixer/triage.sh

Apply locally, with your own git credentials and a hand-written
`$CTX/result.json`: set the env vars apply.sh lists, plus
`PUSH_URL=https://github.com/owencorpening/<repo>.git` and `GH_TOKEN=`.

Tested 2026-11-27 in a throwaway repo (ci-fixer-sandbox): a code regression
fixed and pushed, with CI re-run green; a broken Pages build fixed and
rebuilt; and the revert path, with a forced "cannot fix" verdict.

Tested 2026-11-28 against a scratch repo with a stub `gh`: `not_regression`,
and `cannot_fix` or `revert-fix` after a re-run or a later run passed, change
nothing; `cannot_fix` on a still-failing run still reverts.

Tested 2026-12-01: `triage.sh` against real runs (riffkit 46727589782 and
46730821800, macOS never got a runner: **infra**; Draftsman 45689236786 and
45688967059, real test failures: logs collected, unchanged), and `apply.sh`
with a stub `gh`: infra re-runs the failed jobs on attempt 1 and not on
attempt 2; `cannot_fix` with `LOGS=none` opens an issue and reverts nothing;
`cannot_fix` with a log still reverts.

Tested 2026-12-07: job logs are fetched with `curl`, not `gh api`, and colour
codes are stripped. Newer `gh` refuses to print a body with terminal escape
sequences, so every oat-analytics log came back "unavailable" (oat-tools#76).
oat-analytics 47906138670: `logs=none` before, `logs=ok` after, with the
GoatCounter 404 in `log.txt`. Draftsman 45689236786: log still collected.
