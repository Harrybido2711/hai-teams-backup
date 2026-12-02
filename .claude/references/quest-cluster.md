# Quest

<!-- size-budget: 11600 -->

Northwestern's cluster. Key-based SSH to `uwr0681@login.quest.northwestern.edu`
(`~/.ssh/id_ed25519`); project space `/gpfs/projects/p32983/`. **Each benchmark's remote path is on
its page in [benchmarks/](benchmarks/README.md)** — read it there, never infer it from the local
tree. Never ask for or use the NetID password. `client_global_hostkeys_prove_confirm ... libcrypto`
on connect is cosmetic; filter it out.

**Hard boundary:** under `/projects/p32983` touch only this account's (`uwr0681`) entries — the
four team-process folders (`Action_`, `Interpersonal_`, `Transition_processes_benchmarks/` and
`Tasks_benchmarks/`) and, since 2026-12-02, the rest of origin's top level (`LLM_as_judge/`,
`Results/`, `PLAN.md` and the like), put there when the user had Quest matched to origin main. The
other flat folders — `bbh`, `mmlu`, `LLMs-Planning-main`, `TruthfulQA-main`,
`sycophancy-eval-main`, `SQA Release 1.0`, the `*_DocVQA` copies, `pythonenvs` (`cpz1698`), `eval`
(`wxw6517`), `gen-ai-ngt` (`gdg0095`) — belong to other accounts. `ls -l` names the owner; check it
before touching anything at that level. An old flat path such as
`/gpfs/projects/p32983/NegotiationToM` is stale.

## Transferring

Transfer with `ssh quest "cat > $REMOTE/$f" < $LOCAL/$f`, then **verify with `md5sum`**. Never
assume a transfer landed. **Never overwrite `.env` on Quest** and never copy it out — it exists only
there; if it goes missing, copy it from a sibling directory of ours on Quest — from NegotiationToM,
`cp ../EmoBench/.env .env`.

**Transfer every locally modified file as one set, not the one you happened to edit.** The unit of
a sync is the whole change — everything touched since the last transfer goes up together and is
hashed together. The user's rule, 2026-09-07. The shared core and its runners are the sharpest case:
the runners import the core, so a runner sent without it dies at import and a core sent without the
runners breaks whichever runner used a signature that changed. But it is not only that pair —
**compare the whole set before submitting**, because drift is never confined to the model being
worked on.

### The pre-submit gate, and how it goes blind

`.claude/settings.json` wires a `PreToolUse` hook on `Bash` to
`.claude/scripts/sbatch_sync_gate.py`. It runs the sync check before any command containing the
submit keyword, and its contract is:

| checker exit | gate |
|---|---|
| 0 · in sync | silent, command proceeds |
| 1 · drift | **blocks**, printing which files differ |
| 2 · check could not run | **allows, with a warning** — it fails open on purpose |

Three things about it are worth knowing before trusting it:

- **It only covers NegotiationToM.** `check_quest_sync.py` resolves that one directory and globs
  `NEG_*`; there is no per-benchmark argument. A submit for EmoBench or DocVQA therefore gets
  exit 0 — *in sync* — on the strength of a comparison that never looked at the benchmark being
  submitted. Verified 2026-08-22: 41 files compared, all NegotiationToM's. For anything else, run
  `python3 .claude/scripts/sync_audit.py <benchmark>` before submitting — it reads both paths from
  the benchmark's page and compares every code file.

- **A stale local path makes it protect nothing, silently.** The 2026-08-19 reorganisation moved
  `NegotiationToM/` under `Interpersonal_processes_benchmarks/`; the checker then found zero code
  files, exited 2, and every submit took the allow-with-warning branch while the gate still looked
  wired up. `check_quest_sync.py` now *searches* for the folder and honours a `NEG_LOCAL_DIR`
  override, but the lesson generalises: after any move, run the checker by hand and confirm it
  reports a non-zero file count on both sides.
- **It triggers on the keyword appearing anywhere in the command text**, including inside a quoted
  commit message or a heredoc that merely mentions it. That is a false positive, not a bug to fix by
  narrowing the match — a gate that under-triggers is invisible, while one that over-triggers is
  merely annoying. Reword the command and move on.

`python3 .claude/scripts/check_quest_sync.py` does this comparison and exits 1 on drift. The manual
form — hash both sides, sort **by filename**, `join` — is written out per benchmark on its page,
because the file globs and the remote directory differ.

**Print the row count of both `.md5` files before believing the result.** This check has two silent
failure modes, both hit in practice:

- zsh does not word-split an unquoted `$FILES`, so `md5 -r $FILES` treats the list as a single
  filename and both sides come back empty — which `diff` happily calls "in sync";
- `join` needs input sorted on the join field, so sorting by hash makes it report every file as
  missing from both sides at once.

## Replacing the code under a broken run

The sequence is fixed: **`scancel` first, then transfer, then resubmit.** Do not transfer under a
live job and hope it picks the change up — a running Python process has already imported its modules
and will finish the run on the old code regardless of what is on disk.

**Stale checkpoints after a config change.** If the fix altered the prompt or the decoding config,
the rows already in the checkpoint were produced under the old one and resume will keep them.
Archive to a timestamped directory instead — a result set holding two configurations is worse than
redoing the rows. Say which you did and why.

**Do not count on a SIGTERM handler's final save.** On PlanBench, `scancel` has never once
triggered it (2026-11-19): each shard kept only its last periodic save. Any core whose design
relies on a stop writing the row in flight is untested on Quest until a cancelled job shows that
row. Cause and evidence: [planbench.md](benchmarks/transition/planbench.md), `--slices` bullet.

## SLURM

```bash
#SBATCH --account=p32983
#SBATCH --partition=long
#SBATCH --nodes=1 --ntasks=1 --mem=8GB
#SBATCH --time=7-00:00:00

module purge
export PYTHONUNBUFFERED=1        # or the log stays empty while the job runs
/projects/p32983/pythonenvs/hai-teams/bin/python <script>.py --task all --save-every 20
```

Measured partition ceilings (`sinfo`): `short` 4h, `normal` 2 days, `long` 7 days.
`sbatch` / `squeue -u uwr0681` / `sacct -X` / `scancel <id>`.

Prefer a single job. Shard only when a run is genuinely too long. Shard outputs **must** carry a
shard tag (`{model}_shard{N}of{M}.jsonl`); writing an `_overall.csv` without one made each shard
overwrite the last, leaving only one category's results.

**How many shards is the maximum? Neither ceiling you would think to check is the one that binds.**
Measured 2026-08-26:

| Ceiling | Value | Shards it allows |
|---|---|---|
| Quest `MaxArraySize` | 20,000 | 20,000 |
| Quest `MaxJobsPU` / association `MaxJobs` | 5,000 | 5,000 |
| OpenAI key: 5,000 RPM | at a measured 15.7 calls/min a shard | ~318 |
| OpenAI key: 2,000,000 TPM | at a measured 379 tokens a call | ~336 |

**The standing answer is 5, and it is a fix rather than a convention.** `DocVQA/OPENAI_EVAL_NOTES.md`
records the incident: at 10 shards, 850 tokens an image × 30 req/min ≈ 255,000 TPM against a
**200,000 TPM** limit, plus a Tier-1 **10,000 requests/day** ceiling that retries were burning three
at a time. The fix was `--array=0-9` → `--array=0-4` and a 2.5 s sleep, giving ≈126,000 TPM. **Do not
raise it above 5 on the strength of the table above.** Two things in it have changed and one has not
been rechecked:

- **TPM is now 2,000,000, ten times the limit that produced the 5.** The account is no longer Tier 1.
- **RPD is not in the response headers and is unestablished.** It was the *harder* constraint in that
  incident, and 5,349-question DocVQA is where it bit. A 400-item EmoBench run cannot reach it; a
  DocVQA rerun still might.
- Per-job startup binds before any of this on a small benchmark: at 40 shards EmoBench's 400 items
  give each job 10 items, ~38 s of work behind ~15 s of interpreter, pandas import and data load.
  **Keep at least ~25 items a shard.**

So: **5 stays the default.** Going higher is a measured decision per benchmark — establish RPD first,
and climb a ladder (5 → 10 → 20), judging each rung before the next and keeping the highest that
stayed healthy, rather than reasoning from a headline number. Climb, never descend: a rate limiter
shaped by recent traffic lets one oversized burst depress every rung measured after it. 22 jobs have run concurrently here without trouble, so Quest
is not what will stop you.

**Before adding shards, look at the sleep.** These runners `time.sleep(2.0)` between items, which is
over half of a 3.8 s/item cycle — 400 items spend 13 of their 25 minutes deliberately idle. That
throttle was sized for an older key. At 5,000 RPM one unsharded shard could run at 83 calls/min and
still be inside the limit, so **lowering the sleep buys more than sharding does, and costs no extra
jobs.** Measure it on a slice before changing it in a runner that is producing numbers.

**Run order:** preflight → pilot (a small fraction of the data, reviewed before anything else) →
full run → merge if sharded. The exact script names are on the benchmark's page.

## Reading the live state

Output lives under `<model folder>/results/` — pilot and full-run paths, the task names and the log
filenames are on the benchmark's page.

```bash
squeue -u uwr0681 -o "%.12i %.16j %.9P %.9T %.10M"           # queued and running
sacct -X -j <ids> -o JobID,JobName%18,State,ExitCode,Elapsed # finished
```

**Judge progress by rows written, not by job state.** SLURM reports RUNNING for a process hung
inside an API call. Gemma once sat that way for over two hours with an empty log while the queue
looked perfectly healthy.

```bash
for d in <BENCH>_*; do                      # model folders, e.g. NEG_* / EMO_*
  for t in <task> <task>; do                # task names come from the benchmark's page
    f=$(ls $d/results/pilot/$t/*.jsonl 2>/dev/null | head -1)
    [ -n "$f" ] && echo "$d/$t $(wc -l < $f) rows, written $(date -r $f +%H:%M:%S)"
  done
done
```

A file untouched for longer than a checkpoint interval (20 items) plausibly takes is a stall,
whatever the queue says.

**Halt markers are the cheapest signal there is** — check them before grepping any log:

```bash
ls <BENCH>_*/*_HALT.txt 2>/dev/null     # a criteria run's carry its tag: rep1_BILLING_HALT.txt
```

`BILLING_HALT` needs a human to top the account up; `QUOTA_HALT` clears when the provider's daily
window resets; `FAILURE_HALT` means the provider was failing outright or intermittently. Each file
says whether the checkpoint needs pruning before a resubmit — quote that line rather than guessing.
Markers are cleared at the start of every run, so one that exists is always about the current run.
**In a per-task array, a missing marker proves nothing**: every array task clears the folder's
markers when it starts, so a task starting after another halted deletes that marker — on
2026-10-12 AwareBench Gemini halted and no marker survived. Grep the logs for `HALT` as well.

## Pulling results down

`bash .claude/scripts/pull_quest_results.sh`. Code flows up, results flow down, never the reverse.
After the unattended watcher was killed, four full runs — 56,774 rows — lived only on the cluster
for hours because the pull had been part of that watcher and nothing replaced it.
