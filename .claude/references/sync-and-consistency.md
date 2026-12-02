# Keeping things in sync

<!-- size-budget: 8600 -->
<!-- One job — the four layers and when each applies — and it grew a layer on 2026-09-07 rather
     than a second job. Layer 4 carries its own procedure because it is the only layer nothing
     automatic checks: no hook fires when a finished model is left out of a workbook. Layer 3 grew
     on 2026-12-01, when origin became a mirror without .claude/: the consequences are the rule. -->

One instruction usually touches more files than it names, and drift is silent by default.

Layer 1 also **reports what mentions the files being committed and was not committed with them**.
That is where drift starts, and the commit is the last cheap moment to see it. It is a report, not a
failure: a mention often needs nothing.

| Layer | What must match | Enforced by | Fires |
|---|---|---|---|
| 1 · local ↔ local | documents with each other | `scripts/check_docs.py` via `.githooks/pre-commit` | every commit |
| 2 · local ↔ Quest | code on disk with code on the cluster; results on the cluster with results on disk | `scripts/check_quest_sync.py` via the `PreToolUse` hook (NegotiationToM only); `scripts/sync_audit.py` for every benchmark, by hand | any command containing the submit keyword; the audit whenever asked |
| 3 · local ↔ git | the working tree with `backup`, and `origin` with main minus the agent files | the rule in `CLAUDE.md`; `.githooks/post-commit` reports; `.githooks/pre-push` refuses a direct push to `origin` | every finished change |
| 4 · results ↔ record | a finished model's rows with its benchmark page and both workbooks | the rule in `CLAUDE.md`; nothing automatic checks it | the user confirms a model's completed run |

Layer 1 rides on layer 3 on purpose: since every finished change has to be committed, the commit is
the one moment every change reliably passes through.

## Does layer 2 apply to this task?

Layers 1 and 3 always run. Layers 2 and 4 are the conditional ones. Layer 2's test is narrow: **did
this task change a file that also exists on the cluster?** A runner, a shared core, an sbatch script or a
config: yes. Documentation, a benchmark page, a local-only script, a note: no.

**When the answer is yes, the unit is the whole change, not the file that made it yes** — every
file this task modified that also exists on the cluster goes up together and is hashed together
(`CLAUDE.md`). Half a change on Quest is drift that no later check attributes to this task.

Two ways to get it wrong: answering *no* because nothing is running — irrelevant, the question is
whether the file exists in both places, since the next submit reads whatever is there; and answering
*yes* by transferring under a live job — a wasted transfer, because the process has already imported
its modules. Cancel first.

Whichever way it goes, **state it**. Silence is indistinguishable from having forgotten.

## Layer 2 — know what it does not cover

The submit gate **fails open** and currently **checks one benchmark only**; both limits, and the
contract of the hook, are in [quest-cluster.md](quest-cluster.md). Closing the second one is item 5
of `PLAN.md` § Open work and is required before the first submit for any other benchmark. A gate
that reports *in sync* after comparing someone else's files is worse than no gate, because nobody
doubts a green result.

## Layer 4 — a finished model reaches the record

**Trigger:** a model has finished a whole benchmark — every task, every row — *and* the user has
confirmed the run is good. Both halves are required. Rows on disk are not a result until the user
says so, the same gate as phase 3 and for the same reason: whether the numbers can be believed is
theirs to judge. Do not write a model into the workbooks on the strength of a job that merely
exited. **The confirmation is the only gate: once it is given, record the run straight away, without
asking a second time** (the user's rule, 2026-11-06).

**Then, in one edit, the model reaches three places:**

1. **Its benchmark's page** under `references/benchmarks/<group>/` — the results table: coverage,
   the headline score, and the unusable-row counts (`no_marker`, `empty`) that say whether the score
   can be read at face value. Per-task cells stay in the workbooks; the page holds the summary and
   the caveats.
2. **`Results/Tempo_results.xlsx`** — always. Every model that has run gets a column here, selected or not.
3. **`Results/Final_result.xlsx`** — only if the model is selected — `PLAN.md` names which. A model that is not selected never
   earns a cell here, and a blank stays blank until the *selected* model runs.

Then run `python3 Results/result_rows.py` — a recorder recreates its sheet without the highlighted
result row, and the build refuses a sheet that lacks one — rebuild `Results/results.db` from them,
and refill the handed-out summary with `python3 Results/summary_tables.py`:
[results-db.md](results-db.md). So does any other edit to a workbook or a criteria file.

**Rebuild the cells from the result files on disk, never from another summary.** Aggregate the
per-task output, not a roll-up written by a previous run: bbh's slot-level `*_bbh_overall.csv` was
overwritten by a repair that re-ran five of twenty tasks, and reading it put Gemma into
`Tempo_results.xlsx` 0.089 low. The benchmark's page names its own authoritative file.

**Update the sheet's notes in the same edit** — `Results/sheet_notes.py`, which
`Results/result_rows.py` writes under the sheet. A number whose notes still describe the previous run
is worse than a blank, because nobody doubts it. State how each column ran (its row of settings), the
source file, the scorer tag, the coverage, and what is left unusable.

**Then check the claims that outlive the run.** `PLAN.md` and `INDEX.md` carry per-benchmark
coverage sentences, and a finished model falsifies whichever one said it had not run.
`check_docs.py --impact <benchmark>` is that work list.

## Layer 3

Committed, then `git push backup main && python3 .claude/scripts/push_origin.py`, per `CLAUDE.md`.
`post-commit` only reports what is unpushed; it never pushes, because publishing stays a decision
someone makes.

**`backup` holds everything; `origin` holds main without the agent files** — `.claude/`,
`.githooks/`, `CLAUDE.md` and `AGENTS.md`, the user's decision of 2026-12-01. The list is `EXCLUDE`
in `push_origin.py`; this sentence names it, nothing else does. `.gitignore` could not do it: an
ignored file is in no commit, so `backup` would lose it too. So local main tracks everything and
`push_origin.py` rebuilds each new commit without those top-level entries — same message, author
and dates, plus a `Mirror-of: <local sha>` trailer it resumes from — and pushes that. Consequences:

- **origin's history is not local history.** `git status` saying main and `origin/main` have
  diverged is expected. Never `git push origin main` — `pre-push` refuses it, since it would put
  the agent files back — and **never `git pull origin`**: merging the mirror deletes them here.
  Local main tracks `backup/main`, so a bare `git pull`, `git push` or VS Code's sync uses `backup`.
- **A clone of `origin` has no rules and cannot rebuild the workbooks.** No `CLAUDE.md`, no
  `AGENTS.md` for Codex, and `Results/*.py` and `aware_criteria.py` import from `.claude/scripts/`.
  `backup` is the complete copy.
- **Is origin current?** `push_origin.py --check` — origin's tree equals main's minus the excluded
  entries, or it says what is wrong. `sync_audit.py` prints the same line.
- **A pull request to `upstream` is opened from `origin`**, so upstream's history must be in the
  mirror. A local merge of `upstream/main` keeps it as a parent in the mirrored commit; a merge of a
  local branch, which carries the agent files, is mirrored with one parent.

## Disagreeing with the check

`git commit --no-verify` exists. Using it says the fix is the *next* commit, not that the finding was
wrong. A check bypassed routinely is the check to change — edit `check_docs.py` and say so.

## When the check itself fails

What each finding means, how to clear it, how to declare an exception, and the two contradictions no
mechanical check can see: [doc-check.md](doc-check.md).
