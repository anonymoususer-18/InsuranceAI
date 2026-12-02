---
description: Run the full verification harness and fix anything that fails
argument-hint: "[--quick] [--service <name>]"
---
Run `node harness/verify.mjs $ARGUMENTS` from the repo root.

1. Read the summary table it prints. For every FAIL row, read the "last 40 lines" block below it.
2. Fix the root cause (not the test) unless the test itself is wrong — if you change a test, say why.
3. Re-run only the failing stage with `--only <stage-id>` until it passes, then run the full command once.
4. Report the final summary table verbatim. Do not claim success unless it ends with `VERIFY PASSED`.
