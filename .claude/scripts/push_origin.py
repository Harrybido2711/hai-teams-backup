#!/usr/bin/env python3
"""Push local main to `origin` without the agent files in EXCLUDE; `backup` keeps everything.

The user, 2026-12-01: origin should not carry the agent files, backup should. EXCLUDE is the one
list of them; `sync-and-consistency.md` § Layer 3 is the one place the documentation names it. `.gitignore` cannot
do that — an ignored file is in no commit, so backup would lose it too. So local main keeps tracking
everything and origin gets a mirror: every local commit since the last one mirrored is rebuilt with
the excluded top-level entries dropped from its tree, keeping its message, author and dates, plus a
`Mirror-of: <local sha>` trailer that tells the next run where to resume. A local commit that changed
only excluded paths has nothing to mirror and is skipped.

    python3 .claude/scripts/push_origin.py            # fetch, mirror, push, verify
    python3 .claude/scripts/push_origin.py --dry-run  # build the mirror commits, push nothing
    python3 .claude/scripts/push_origin.py --check    # is origin/main the mirror of main? (no fetch)

Never `git push origin main`: local main is not origin's history, and `.githooks/pre-push` refuses
any push to origin this script did not make. Never `git pull origin` either — merging the mirror
into local main would delete `.claude/` here. Local main tracks `backup/main`.
"""
import os
import re
import subprocess
import sys

EXCLUDE = (".claude", ".githooks", "CLAUDE.md", "AGENTS.md")  # top-level entries only
REMOTE, BRANCH = "origin", "main"
TRAILER = "Mirror-of"
REPO = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                      check=True, cwd=os.path.dirname(os.path.abspath(__file__))).stdout.strip()


def git(*args, env=None, input=None):
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, env=env, input=input)
    if r.returncode:
        sys.exit(f"git {' '.join(args)} failed:\n{r.stderr.strip()}")
    return r.stdout


def is_ancestor(a, b):
    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], cwd=REPO).returncode == 0


def tree_of(commit):
    return git("rev-parse", f"{commit}^{{tree}}").strip()


def filtered_tree(commit):
    """The commit's tree with the excluded top-level entries dropped."""
    entries = [e for e in git("ls-tree", "-z", commit).split("\0") if e]
    kept = [e for e in entries if e.split("\t", 1)[1] not in EXCLUDE]
    return git("mktree", "-z", input="".join(k + "\0" for k in kept)).strip()


def leaked(commit):
    return [n for n in git("ls-tree", "--name-only", commit).splitlines() if n in EXCLUDE]


def with_trailer(msg, sha):
    msg = msg.rstrip("\n")
    paras = msg.split("\n\n")
    in_block = len(paras) > 1 and all(re.match(r"^[A-Za-z-]+: ", l) for l in paras[-1].splitlines())
    return f"{msg}{chr(10) if in_block else chr(10) * 2}{TRAILER}: {sha}\n"


def mirrored_source(tip):
    """The local commit origin's tip mirrors: its trailer, or the tip itself while origin is still
    plain local history (before the first mirror)."""
    found = re.findall(rf"^{TRAILER}: ([0-9a-f]{{40}})$", git("log", "-1", "--format=%B", tip), re.M)
    src = found[-1] if found else tip
    if not is_ancestor(src, BRANCH):
        sys.exit(f"{REMOTE}/{BRANCH} ({tip[:8]}) mirrors {src[:8]}, which is not in local {BRANCH}: either "
                 f"someone pushed to {REMOTE} by hand or local history was rewritten. Look before going on.")
    return src


def build(tip):
    src = mirrored_source(tip)
    parent, ptree, made, skipped = tip, tree_of(tip), [], []
    for c in git("rev-list", "--reverse", "--first-parent", f"{src}..{BRANCH}").split():
        tree = filtered_tree(c)
        # A merge keeps each other parent that carries no agent files and is not already in the
        # mirror — upstream's commits, so a pull request to upstream sees the merge. A parent that
        # does carry them (a local side branch) is dropped: its changes are in the merge's tree.
        extra = [p for p in git("rev-list", "--parents", "-n1", c).split()[2:]
                 if not leaked(p) and not is_ancestor(p, parent)]
        if tree == ptree and not extra:
            skipped.append(c)
            continue
        an, ae, ad, cn, ce, cd, body = git(
            "log", "-1", "--date=raw", "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd%x00%B", c).split("\0", 6)
        env = dict(os.environ, GIT_AUTHOR_NAME=an, GIT_AUTHOR_EMAIL=ae, GIT_AUTHOR_DATE=ad,
                   GIT_COMMITTER_NAME=cn, GIT_COMMITTER_EMAIL=ce, GIT_COMMITTER_DATE=cd)
        parents = [a for p in [parent, *extra] for a in ("-p", p)]
        parent = git("commit-tree", tree, *parents, env=env, input=with_trailer(body, c)).strip()
        ptree = tree
        made.append((c, parent))
    return parent, made, skipped


def status():
    """(line, ok): whether origin/main as last fetched holds exactly main minus the excluded paths."""
    tip = git("rev-parse", f"{REMOTE}/{BRANCH}").strip()
    bad = leaked(tip)
    if bad:
        return f"{REMOTE}/{BRANCH} {tip[:8]} still carries {', '.join(bad)}", False
    if tree_of(tip) != filtered_tree(BRANCH):
        return f"{REMOTE}/{BRANCH} {tip[:8]} is behind {BRANCH}: run push_origin.py", False
    return f"{REMOTE}/{BRANCH} {tip[:8]} mirrors {BRANCH} without {', '.join(EXCLUDE)}", True


def main():
    argv = sys.argv[1:]
    if "--check" in argv:
        line, ok = status()
        if not ok or "--quiet" not in argv:
            print(line)
        sys.exit(0 if ok else 1)
    git("fetch", "-q", REMOTE)
    tip = git("rev-parse", f"{REMOTE}/{BRANCH}").strip()
    new, made, skipped = build(tip)
    for c, m in made:
        print(f"  {c[:8]} -> {m[:8]}  {git('log', '-1', '--format=%s', c).strip()[:90]}")
    if skipped:
        print(f"  skipped {len(skipped)} commit(s) that change only {', '.join(EXCLUDE)}")
    if new == tip:
        print(f"nothing to push: {status()[0]}")
        return
    if leaked(new) or tree_of(new) != filtered_tree(BRANCH):
        sys.exit("refusing: the built mirror is not main minus the excluded paths")
    if "--dry-run" in argv:
        print(f"dry run: would push {len(made)} commit(s), {tip[:8]}..{new[:8]}")
        return
    r = subprocess.run(["git", "push", REMOTE, f"{new}:refs/heads/{BRANCH}"], cwd=REPO,
                       env=dict(os.environ, HAI_ORIGIN_MIRROR="1"))
    if r.returncode:
        sys.exit(r.returncode)
    git("fetch", "-q", REMOTE)
    line, ok = status()
    print(line)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
