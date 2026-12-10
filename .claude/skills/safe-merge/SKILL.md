---
name: safe-merge
description: Merges finished work into main safely through a pull request. Opens a draft pull request with a Conventional Commits title and a Motivation, Changes and Verification description, rebases it onto the latest main, waits for the pipeline, fixes failures the change caused, marks it ready once everything is green, rebases again if main moved, and squash-merges it. Use whenever work is done and should land on main, or the user says to merge, ship, land, open a PR, raise a pull request, get it into main, or "we're done here", even if they don't say "safe merge". Don't use it to cut a release.
---

# Safe merge

Work reaches main only through a pull request that is rebased onto the latest main and whose pipeline is green on that commit. Open it as a draft, so nobody reviews or merges it while checks run, mark it ready once they pass, then squash-merge it.

The user has asked for the whole merge without stopping for approval: don't ask before pushing the branch, opening the pull request, marking it ready or merging. Do stop and report when a step below says to, rather than working around it.

## 1. Get the branch ready

```sh
git fetch origin
git status --porcelain
git branch --show-current
```

- **On main:** the work must not be pushed to main. Create a branch for it with a short name that says what it does, such as `fix/rate-limit-options`, and commit there: `git switch -c <branch>`.
- **Uncommitted changes:** commit the ones that belong to this work, with messages that say what changed. Leave out files that don't, and never commit secrets such as `.env` files, keys or tokens. If you can't tell whether a change belongs, stop and ask.
- **Rebase onto main:** once everything is committed, `git rebase origin/main`, so the pipeline tests the change on top of current main. If it conflicts, resolve the conflicts when the right result is clear from both sides (`git add`, `git rebase --continue`), and stop and ask when it isn't (`git rebase --abort` first). If the branch was already pushed, the rebase rewrites it: push it with `git push --force-with-lease`. That's the only force push allowed, and only to this work's own branch, never to main or someone else's branch.

Read what the branch changes, since the title and description come from it:

```sh
git log --format='%h %s' origin/main..HEAD
git diff --stat origin/main...HEAD
```

If there's nothing between `origin/main` and the branch, stop: there's nothing to merge.

## 2. Verify it before asking anyone to trust it

The description's Verification section has to say what proves the change works, so make sure something does. Use what you already ran while doing the work. If nothing has, run what the repository uses: its tests and linters for the parts you changed (the README, CI workflows and project skills say which), and, for a change people can see, the project's way of driving the app, such as a verification skill. Fix what fails before going on.

Keep the commands and their results: they go in the description.

## 3. Write the title

Use a [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) title: `<type>(<optional scope>): <description>`.

| Type | For |
| --- | --- |
| `feat` | A new feature or behavior users can see |
| `fix` | A bug fix |
| `docs` | Documentation only |
| `refactor` | Code changes that neither fix a bug nor add a feature |
| `perf` | A performance improvement |
| `test` | Adding or fixing tests only |
| `build` | Build system or dependencies |
| `ci` | CI configuration |
| `chore` | Other maintenance |
| `revert` | Reverting an earlier change |

Pick the type from the biggest change the branch makes for users: a branch that adds a feature and its tests is `feat`. Add `!` after the type or scope for a breaking change, such as `feat(api)!: ...`. The scope is the part of the project it touches, such as `chat`, `worker` or `ui`, when one stands out.

The description says what changes, in the imperative, in lowercase, with no period, and in under about 70 characters: `fix(worker): stop counting OPTIONS requests against the rate limit`, not `fix: bug fix` or `feat: updates`. It becomes main's commit message, so it should make sense to someone reading the history a year from now.

## 4. Write the description

Use these three sections, in this order:

```markdown
## Motivation

Why this work was done: the problem, request or issue behind it, and what's wrong or missing without it. Link the issue if there is one, with `Closes #<n>` when merging should close it.

## Changes

What changed, grouped by component (for example the API, the worker, the UI, the docs), with the files or modules that matter and anything a reviewer should look at closely: a migration, a changed API, a new dependency, a behavior that's deliberately different.

## Verification

What proves it works: the tests, linters and checks you ran and their results, and the steps you followed to see the change working, with what you saw. Say what you couldn't verify, and why.
```

Write it for a reviewer who hasn't seen the work: concrete, specific, and short. End it with the pull request attribution your instructions give, if any.

## 5. Open a draft pull request

```sh
git push -u origin <branch>
gh pr create --draft --base main --head <branch> --title "<title>" --body "<description>"
```

If the branch already has an open pull request (`gh pr view <branch> --json number,isDraft,url`), update its title and description with `gh pr edit` instead of opening a second one, and convert it to a draft with `gh pr ready --undo` if it isn't one.

## 6. Wait for a green pipeline

```sh
gh pr checks <number> --watch --fail-fast
```

Run it in the background if the pipeline is slow. Checks can take a minute to appear: if `gh pr checks` reports none, wait a minute and look again. If the repository still has no checks after a few minutes, stop and report: without a pipeline, green can't be confirmed.

When a check fails, read why: `gh run view <run id> --log-failed | tail -60`.

- **The change caused it**, such as a failing test it touched, a lint or type error in its files, or a build it broke: fix it, commit, push, and wait again. Try up to 3 times. If it still fails, stop.
- **Something else caused it**, such as a flaky test in code the change doesn't touch, a runner or network outage, missing secrets or permissions, or a failure that's also on main: stop. Don't rerun checks until they pass, skip or disable tests, or change the pipeline to get it green.

When you stop, leave the pull request as a draft and report the failing check, its error, what you tried, and the pull request's URL.

## 7. Mark it ready

Once every check has passed:

```sh
gh pr ready <number>
```

## 8. Rebase onto the latest main, then merge

Main may have moved while the pipeline ran. Check right before merging:

```sh
git fetch origin
git merge-base --is-ancestor origin/main HEAD && echo up to date
```

If the branch isn't up to date, rebase it and push it, as in step 1:

```sh
git rebase origin/main
git push --force-with-lease
```

Then go back to step 6: the pipeline has to pass on the rebased commit before it merges. The pull request is already marked ready, which is fine. A failure that appears only after the rebase comes from combining the change with the new main, so treat it as caused by the change.

Once the branch is up to date with main and its checks are green:

```sh
gh pr merge <number> --squash --delete-branch --subject "<title> (#<number>)"
```

Squashing gives main one commit per pull request, titled with the Conventional Commits title.

If GitHub refuses:

- **The branch is behind main**, because main moved again: do the rebase above again, then go back to step 6.
- **A review or another rule is required**, or squashing isn't allowed: stop and report why, with the pull request's URL. Never pass `--admin` or change the repository's rules to get past it.

Then bring your copy up to date: `git switch main && git pull --ff-only`.

## 9. Report

Tell the user:

- **Result:** merged, or stopped and why.
- The pull request's title and URL, and the merge commit on main.
- The checks that ran, any fixes you pushed to get them green, and whether you rebased onto a newer main before merging.
- What you verified in step 2, and what you couldn't.
