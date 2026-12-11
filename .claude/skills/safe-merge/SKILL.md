---
name: safe-merge
description: Merges finished work into main safely through a pull request. Rebases the branch onto the latest main, runs the repository's tests, type checks, linters and format checks locally and fixes failures the change caused, opens a pull request with a Conventional Commits title and a Motivation, Changes and Verification description, and squash-merges it without waiting for CI. Use whenever work is done and should land on main, or the user says to merge, ship, land, open a PR, raise a pull request, get it into main, or "we're done here", even if they don't say "safe merge". Don't use it to cut a release.
---

# Safe merge

Work reaches main only through a pull request that is rebased onto the latest main and passes the repository's checks locally on that commit, then gets squash-merged. Don't wait for CI: it's been the main bottleneck, so the local checks are the gate. CI still runs on the pull request and on main.

The user has asked for the whole merge without stopping for approval: don't ask before pushing the branch, opening the pull request or merging. Do stop and report when a step below says to, rather than working around it.

## 1. Get the branch ready

```sh
git fetch origin
git status --porcelain
git branch --show-current
```

- **On main:** the work must not be pushed to main. Create a branch for it with a short name that says what it does, such as `fix/rate-limit-options`, and commit there: `git switch -c <branch>`.
- **Uncommitted changes:** commit the ones that belong to this work, with messages that say what changed. Leave out files that don't, and never commit secrets such as `.env` files, keys or tokens. If you can't tell whether a change belongs, stop and ask.
- **Rebase onto main:** once everything is committed, `git rebase origin/main`, so the checks test the change on top of current main. If it conflicts, resolve the conflicts when the right result is clear from both sides (`git add`, `git rebase --continue`), and stop and ask when it isn't (`git rebase --abort` first). If the branch was already pushed, the rebase rewrites it: push it with `git push --force-with-lease`. That's the only force push allowed, and only to this work's own branch, never to main or someone else's branch.

Read what the branch changes, since the title and description come from it:

```sh
git log --format='%h %s' origin/main..HEAD
git diff --stat origin/main...HEAD
```

If there's nothing between `origin/main` and the branch, stop: there's nothing to merge.

## 2. Run the checks locally

The local checks replace waiting for CI, so run everything CI would run on the change, on the rebased commit:

- **Tests, type checks, linters and format checks** for every part the branch touches. Take the commands from the CI workflows (`.github/workflows/`), the READMEs and the project skills, and run them as CI does. In this repository that's, in `backend-go/`: `gofmt -l .` (must print nothing), `go run honnef.co/go/tools/cmd/staticcheck@2025.1.1 -tags evals ./...`, `go vet -tags evals ./...` and `go test ./...`; and in `ui/`: `pnpm run lint`, `pnpm exec tsc -b`, `pnpm test`, and `pnpm run landing:build` when the landing page changed.
- **For a change people can see**, the project's way of driving the app, such as a verification skill.

Results from earlier in the work count only if nothing has changed since, including the rebase.

When a check fails, read why:

- **The change caused it**, such as a failing test it touched, a lint, type or format error in its files, or a build it broke: fix it, commit, and run the checks again. Try up to 3 times. If it still fails, stop.
- **Something else caused it**, such as a flaky test in code the change doesn't touch, a missing tool or service on this machine, or a failure that's also on main: stop. Don't skip or disable tests, or change the checks' configuration, to get them passing.

When you stop, don't open or merge the pull request. Report the failing check, its error and what you tried.

If a check can't run here at all, such as the app bundle build that needs signing, say so in the Verification section rather than stopping.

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

What proves it works: the tests, type checks, linters and format checks you ran locally and their results, and the steps you followed to see the change working, with what you saw. Say what you couldn't verify, and why.
```

Write it for a reviewer who hasn't seen the work: concrete, specific, and short. End it with the pull request attribution your instructions give, if any.

## 5. Open the pull request

```sh
git push -u origin <branch>
gh pr create --base main --head <branch> --title "<title>" --body "<description>"
```

If the branch already has an open pull request (`gh pr view <branch> --json number,isDraft,url`), update its title and description with `gh pr edit` instead of opening a second one, and mark it ready with `gh pr ready` if it's a draft.

## 6. Rebase onto the latest main, then merge

Don't wait for the pipeline. Check that main hasn't moved right before merging:

```sh
git fetch origin
git merge-base --is-ancestor origin/main HEAD && echo up to date
```

If the branch isn't up to date, rebase it, push it as in step 1 (`git push --force-with-lease`), and run the checks from step 2 again on the rebased commit. A failure that appears only after the rebase comes from combining the change with the new main, so treat it as caused by the change.

Once the branch is up to date with main and its local checks pass:

```sh
gh pr merge <number> --squash --delete-branch --subject "<title> (#<number>)"
```

Squashing gives main one commit per pull request, titled with the Conventional Commits title.

If GitHub refuses:

- **The branch is behind main**, because main moved again: do the rebase above again.
- **Required status checks, a review or another rule is required**, or squashing isn't allowed: stop and report why, with the pull request's URL. Never pass `--admin` or change the repository's rules to get past it.

Then bring your copy up to date: `git switch main && git pull --ff-only`.

## 7. Report

Tell the user:

- **Result:** merged, or stopped and why.
- The pull request's title and URL, and the merge commit on main.
- The checks you ran locally and their results, any fixes you made to get them passing, and whether you rebased onto a newer main before merging.
- What you couldn't verify locally, and that CI is still running on main, so a failure there shows up after the merge.
