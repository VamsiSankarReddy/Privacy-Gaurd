---
name: privacyguard-branch
description: Create or switch PrivacyGuard feature branches safely while preserving all uncommitted work.
---

# PrivacyGuard Branch

Use only when the user asks to create or switch a feature branch, or when `$privacyguard-commit` requires moving work off protected `master` before a requested commit. Do not create or switch branches during routine setup, reviews, or unrelated work.

## Branch naming

- New functionality: `feature/<feature-name>`.
- Bug or regression: `fix/<issue-name>`.
- Documentation only: `docs/<change-name>`.
- Use lowercase kebab-case. Pick the type from the requested change, not from a guess about unrelated working-tree changes.

## Workflow

1. Run native Git `status --short --branch`, `branch --show-current`, `branch --list`, and inspect the configured remote and relevant remote branch refs. Inspect staged, unstaged, and untracked changes before any switch.
2. Preserve the working tree. Do not stash, reset, clean, discard, or stage changes as part of branch creation.
3. Verify that the proposed name is unused locally and on the remote. Never overwrite an existing branch. If it exists, append a simple unused suffix such as `-2`, then check again.
4. Create and switch with native Git `git switch -c <new-branch>` only after the user’s branch request or the authorized commit workflow. This preserves compatible uncommitted changes. If Git refuses because changes would be overwritten, stop without resolving by discarding or stashing them and report the conflicting paths.
5. Verify the new current branch and run `git status --short --branch` again. Report the branch name and any preserved changes.

## Stable branch policy

Never commit, push, or merge directly to `master` or another protected default/release branch. Never force-push, delete, rename, or overwrite a branch. This skill creates or switches branches only; use `$privacyguard-commit` for an explicitly requested commit workflow.
