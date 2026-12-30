---
name: privacyguard-commit
description: Run the user's controlled local Git review, test, commit, push, and verification workflow when they say “commit this”.
---

# PrivacyGuard Commit

Invoke this workflow only when the user says “commit this” or gives an equivalent explicit commit instruction. The user has authorized the commit and push sequence below. Do not commit or push unrelated user work.

## Required sequence

1. From the repository root, inspect `git status --short --branch`, `git branch --show-current`, configured remotes, staged and unstaged diffs, and all untracked files. Inspect the full contents of each in-scope change, including deletions and renames. Identify unrelated or user-owned changes and leave them untouched.
2. Check changed paths for ignored files with `git check-ignore -v` and review relevant ignored/untracked candidates. Look for credentials, tokens, private keys, `.env`, local databases, uploads, protected documents, virtual environments, and generated sensitive output. Report only file/path and finding type; never print secret values. Do not stage secrets or ignored files.
3. Run `git diff --check`. Run relevant tests; for Python behavior or test changes, run `.\.venv\Scripts\python.exe -m pytest -q` from the repository root. Record exact commands and actual results. Fixes are outside this skill unless the user also requests fixes.
4. Review the complete proposed commit with `$privacyguard-review`. For security-sensitive changes, use `$codex-security:security-diff-scan` when its managed tools are available and the requested review authorizes the scan. If unavailable, do a local manual security review and state that limitation; never claim a managed scan ran.
5. If the current branch is `master`, create and switch to a new appropriate branch before committing, preserving all work. Use `feature/<feature-name>` for functionality, `fix/<issue-name>` for corrections, or `docs/<change-name>` for documentation. Never commit on `master` or another protected default/release branch.
6. Check both local and remote refs before creating the branch. Never replace an existing branch. If the natural name exists, choose an unused descriptive suffix. Use native Git. Do not stash, reset, clean, discard, or rewrite history. If switching would conflict with user changes, stop and report the blocker.
7. Stage only files that belong to this requested commit, using explicit paths. Recheck `git status`, `git diff --cached`, `git diff --check`, secret/ignored-file status, and the final staged contents. Do not include unrelated staged changes.
8. Commit with a concise, descriptive message. Never force-push. Push only the current feature branch to its configured remote; set upstream when needed. Do not push a protected branch.
9. Verify the local commit with `git show --stat --oneline HEAD`, verify the current branch and clean/remaining working-tree state, and confirm the remote branch points to the same commit using `git ls-remote --heads <remote> <branch>`.
10. Report the branch, commit hash/message, pushed remote ref, tests, security-review status, and any remaining uncommitted changes. If no usable remote exists or push fails, keep the local commit and report the exact blocker; never rewrite or force-push to recover.

## Safety limits

- Never commit directly to `master`, force-push, overwrite existing branches, merge to `master`, discard changes, or commit credentials/private documents.
- Never use GitHub connector operations for local Git state. Use native Git for status, branch, diff, add, commit, fetch, and push. The GitHub integration may provide remote issue/PR context only.
- Do not fabricate checks. Do not state that a scan, test, or remote verification succeeded unless it actually completed.
