# Unsplash and Pexels keys: checklist, proxy, or neither?

Checked 2026-12-25 for [issue #4](https://github.com/owencorpening/oat-tools/issues/4), from code and git history only. No key was read or tested.

**Recommendation: neither. Remove the old copy, then close the issue.** The two places that had to match were image-capture's Apps Script and the `oat-publishing-ledger` Worker. The Apps Script's code was deleted on 2026-12-23, so only the Worker should still need these keys. Deleting code from a repo doesn't switch off a deployed web app, though, so its copy may still be live until Owen removes it.

## What reads the keys today

| Where | `UNSPLASH_ACCESS_KEY` | `PEXELS_ACCESS_KEY` |
|---|---|---|
| The Worker (`tools/d1/worker/imageProviders/`) | `unsplash.js:9, 27, 45, 95` | `pexels.js:9, 105` |
| The local test server (`tools/d1/worker/local-dev-server.js`), from the shell's environment | line 22 | line 23 |
| `extensions/image-staging/test-data/setup-test.sh`, from the shell's environment | – | line 66 |

Nearby, but not the same:

- **Draftsman** has a Pexels key of its own under another name, `DRAFTSMAN_PEXELS_KEY` (`sources/pexels.json:27`), or in the keychain. It is a separate setting, but Owen may have put the same key in it. It doesn't use Unsplash's API.
- **`oatImages.unsplashAccessKey`** is a setting of the image staging extension (`package.json:171`) that no code reads.
- **CreditLine** (`oat-creditline`, once image-capture) reads neither. Until commit `c3f671e` (2026-12-23) its `Code.gs` read both from Script Properties, on lines 4 and 5.

**Only Owen can see:** whether the Script Properties still hold the keys, whether the web app is still deployed, what the Worker's secrets are, and whether Draftsman has the same Pexels key.

## Could the old Apps Script still be in use?

Yes. Three things can still call it, if they were set up with its address:

- CreditLine 1.x in Chrome. On 2026-12-25 the store still had 1.0.1, which sends captures to a web app.
- The old bookmarklet. The newer one in `tools/bookmarklet/` goes to the Worker instead.
- A time-driven trigger for `syncFromLedger`, if one was left on. The Worker has done that job itself since then.

**To tell in two minutes:**

1. Open [My Executions](https://script.google.com/home/executions) and look for the image-capture project. Type **Webapp** means a browser called it; **Time Driven** means a trigger did. ([Google's page](https://developers.google.com/apps-script/guides/dashboard))
2. Open CreditLine's options in Chrome. A web app address there means it still sends captures to the script.

A quiet list isn't proof: it may only mean no image was captured lately. Step 2 and the bookmark decide it.

## The choices

| | To set up | To keep up |
|---|---|---|
| **Remove the old copy, close the issue** | about 20 minutes, once | nothing: one copy of each key |
| Checklist | a few lines in the credential SOP | two places to change at every rotation (every 90 days), for a script whose code is gone |
| Worker proxy | bring back and change the deleted `Code.gs`, add an endpoint to the Worker, deploy both | two deployments, and a token between them that has to match instead |

Nothing is lost by removing it: the Worker looks up the photographer itself when a capture arrives (`tools/d1/worker/index.js:352`).

## Steps for Owen, in this order

1. **Stop the callers.** Clear the web app address in CreditLine's options, or install 2.0. Delete the old bookmarklet. If captures should still reach the ledger, install the one from `tools/bookmarklet/` first.
2. **Switch the web app off.** In the Apps Script project: **Deploy → Manage deployments**, choose the deployment, **Archive**. This can be undone. ([Google's page](https://developers.google.com/apps-script/concepts/deployments)) Under **Triggers**, delete any that are left.
3. **Capture one Unsplash and one Pexels image** the way you do now, and check that the photographer is filled in. If something broke, redeploy the archived deployment.
4. **Delete the script's copies.** **Project Settings → Script Properties**: remove `UNSPLASH_ACCESS_KEY`, `PEXELS_ACCESS_KEY`, `SECRET_TOKEN` and `LEDGER_API_TOKEN`. The last two were there only for this script.
5. **Make new keys**, so any forgotten copy stops working. By the inventory's 90 days both were due in mid-November. For each, make the new key at the provider, then in `tools/d1/worker` run `npx wrangler secret put UNSPLASH_ACCESS_KEY` or `npx wrangler secret put PEXELS_ACCESS_KEY` (it asks for the value, so the key stays out of the shell history). Repeat step 3, and only then delete the old key. If Draftsman has the same Pexels key, change it there too.
6. **Update `credentials-inventory.md`** in oat-standards: one location for both keys, the new dates, no `image-capture-secret-token` row, and no Script Properties in the `ledger-api-token` row or the note on duplicate locations.
7. **Close #4.**

If step 1 shows that you still want the Apps Script, don't close the issue: choose the checklist, and put it under "Rotation itself" in `sops/guardrails/sop-credential-lifecycle.md`.

## Left over

- `LEDGER_API_TOKEN` still has more than one copy after this: the Worker, `~/.oat-secrets/ledger-api-token` or the VS Code setting, and any installed bookmarklet. Changing it means changing all of them. That is outside #4.
- `tools/d1/README.md` and `docs/user/image-pipeline-quickstart.md` still say the Apps Script forwards captures. Correct them after step 2.
