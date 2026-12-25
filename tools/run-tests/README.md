# Running the tests

```bash
npm ci        # once
npm test      # every test, JavaScript and Python
npm test -- stats-scraper tools/site/test/pages.test.js   # only these folders or files
```

`npm run test:site` and the other narrower commands do the same for one folder.
The `Tests` workflow runs `npm test` on every pull request and push to `main`.

- **Adding a test:** name it `something.test.js` or `test_something.py`,
  anywhere. There is no list to add it to. It needs Node 24 and Python 3 only
  (the brand kit's tests also use the packages in `tools/brand-kit/.venv`, and
  skip the drawing without them).
- **Every failure is reported,** each with its full output, then a summary.
- **Nothing is left out quietly.** A file that looks like a test but wouldn't
  run (`x.spec.js`, a helper in a `test` folder, a script that loads
  `unittest`) fails the run. Rename it, or list it with a reason in
  `NOT_TESTS` in `find-tests.js`. Skipped tests are printed with their reason.
- **Tests can't use real data or services.** Each file gets an empty home
  folder and no tokens. Node and Python can only connect to this computer;
  anything else fails the file, even if the test hides the error. `curl` and
  `git` started by a test are given a proxy that doesn't exist, which stops
  them but isn't recorded.
- A file that takes over 5 minutes is stopped (`TEST_TIMEOUT_MS` changes that).
