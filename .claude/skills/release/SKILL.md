---
name: release
description: Cuts a new Capri release. Reads the changes since the last release tag, aborts if any of them is unfinished work that could break a user-facing feature, brings the verify-capri journeys up to date with them and runs every one, picks the version bump (always a patch before 1.0.0), opens a pull request with the version bump, merges it once its checks pass, tags the merge commit, which makes GitHub Actions publish the signed DMG, and reports whether the release succeeded. Use whenever the user asks to release, ship, publish or tag a new version of Capri, cut a beta or prerelease, or bump the app's version, even if they just say "new release" or "ship it".
---

# Release Capri

Pushing a `v*` tag runs [release.yml](../../../.github/workflows/release.yml). It checks the tag matches `ui/package.json`'s version and that the commit is on main. Then it waits for CI on that commit, signs and notarizes the `.app` that CI built, and publishes a GitHub release with the DMG and GitHub's auto-generated notes. Nothing is committed to main directly. This skill checks the app against every verify-capri journey, ships the version bump through a pull request, tags the merge commit, and waits for the release.

The user has asked for the whole release without stopping for approval. Don't ask before pushing, opening or merging the pull request, or tagging. Do stop and report if a check below fails, rather than working around it.

## 1. Check the starting point

```sh
git switch main
git fetch origin --tags
git status --porcelain
```

- **Uncommitted changes:** stop and say which files. A release ships only committed work, and the user decides what goes in.
- **Main is behind origin/main:** pull with `git pull --ff-only`. If main and origin/main have diverged, stop.
- **Commits ahead of origin/main:** stop. Everything reaches main through a pull request, so the user decides what to do with them.

Then pin the commit this release is for:

```sh
base=$(git rev-parse HEAD)
```

The release covers `$base` and nothing after it. Commits that reach main while the skill runs belong to the next release: don't pull them in, read them or verify them. The user invokes the skill again to release them. Every step below reads `$base`, not `HEAD` or `origin/main`.

## 2. Read the changes

Find the last release and read everything since it:

```sh
last=$(git describe --tags --abbrev=0 --match 'v*')
git log --format='%h %s%n%b' "$last".."$base"
git diff --stat "$last".."$base"
```

If there are no commits since `$last`, stop: there's nothing to release.

Read the diffs of the commits whose subject alone doesn't tell you what they change for users, and list the user-facing changes: steps 3, 4 and 5 use the list.

## 3. Check that nothing is half done

A release ships everything on main since the last one, and users get whatever they can reach in the app, whether or not it was meant for this release. So every change must be finished, or kept out of their reach. Look for unfinished work:

```sh
git diff "$last".."$base" -- backend-go ui/src ui/src-tauri | grep -nE '^\+.*(TODO|FIXME|XXX|HACK|WIP|not implemented|unimplemented|panic\("todo|t\.Skip|\.skip\(|\.only\()' || true
git log --format='%h %s' "$last".."$base" | grep -iE 'wip|draft|part [0-9]|temp|hack' || true
```

These are only leads: read the code around each one. Then check each user-facing change from step 2 end to end:

- **The UI and the backend match.** Every API path, field and tool the UI or agent uses exists and does what the caller expects. A button that calls a route that isn't there, or a form field the API ignores, is unfinished.
- **Existing features still work as before.** A change to shared code, the database, the API, or the agent's tools and prompts didn't leave a feature half moved over, such as a renamed field one caller still sends, or a migration whose data an old screen still reads the old way.
- **Nothing a user can reach is a stub,** such as a page that only says "coming soon", a menu item that does nothing, or a setting that's saved but never used.
- **Tests weren't switched off** to get past a change: no new skipped tests or `.only`.

Unfinished work can ship when users can't reach it and it changes nothing they use: for example, a feature hidden by a flag that's off in [feature.json](../../../feature.json) (checked with `isEnabled(...)` in `ui/src`), or backend code nothing calls yet. Name it in the report.

If any unfinished work is reachable by users, or breaks or changes an existing user-facing feature, **abort the release**: don't create a branch, bump, open a pull request or tag. Report it as an aborted release, with each problem's commit, file and line, the feature it breaks or leaves unfinished, and what would finish or hide it. The journeys in step 6 are the second check: one that fails because of unfinished work aborts the release the same way.

## 4. Pick the version

Classify the release by the biggest change it ships to someone using or running the app:

- **Major: breaking change.** Users must do something, or they lose something, when they update. For example: a feature or setting is removed, saved settings or data aren't carried over, a required setup step is new, or an integration or API the app talks to needs a different configuration.
- **Minor: non-breaking change.** New features, or changes in how existing features behave, that work without users doing anything.
- **Patch: bug fixes only.** This includes releases that only fix bugs, update docs, change CI or tests, or refactor code.

A database upgrade that the app runs by itself isn't breaking, even though older versions can't open the upgraded database. The app backs up the database first, so users don't need to act.

Before 1.0.0, every release is a patch, whatever it changes: the app is pre-release, so breaking changes are expected. If the last version starts with `0.`, the new version is `0.Y.(Z+1)`. Still classify the changes, since the report lists them.

From 1.0.0 on, apply the bump to the last version, `X.Y.Z`:

| Change | New version |
| --- | --- |
| Major | `(X+1).0.0` |
| Minor | `X.(Y+1).0` |
| Patch | `X.Y.(Z+1)` |

If the user asks for a beta or prerelease, append `-beta.N`, such as `0.2.0-beta.1`. Use the next `N` after the existing tags for that version. A hyphen in the tag makes the GitHub release a prerelease. If the user names a version, use theirs.

Write down the bump and the commits that decided it. The report in step 10 needs them.

Start the release branch from `$base`, which every commit below goes on:

```sh
git switch -c "release/v<version>" "$base"
```

## 5. Bring the verification journeys up to date

The [verify-capri](../verify-capri/SKILL.md) skill drives the real UI, API and worker through the journeys in its [feature map](../verify-capri/features/README.md). A journey written for an older version fails, or worse passes, without proving the release works, so update them before running them.

Go through the user-visible changes you found in step 2, and for each one check the journeys against the code:

- **New feature:** it has a feature file, following the map's feature entry contract, and a line in the map's Features list.
- **Changed feature:** the steps, ARIA roles, names, labels and expected results in its feature file match the code in `ui/src/components/**` and the API. Find a renamed button or label in the code, not by guessing.
- **Removed feature:** its feature file and map line are gone, and no other file links to it.
- **Agent tools or prompts:** the stub in [fake-llm.mjs](../verify-capri/scripts/fake-llm.mjs) calls the tools by their current names and arguments, and the stub table in verify-capri's SKILL.md says what each marker does.

If you changed anything, commit it before going on, so the release ships with the journeys that checked it:

```sh
git add .claude/skills/verify-capri
git commit -m "Update the verify-capri journeys for v<version>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

## 6. Run every verification journey

Follow verify-capri's SKILL.md: run every feature file listed in the map, each in its own run with `v up`, `v doctor`, the file's steps, and `v down`. Runs with different names can run at the same time, so run several at once if you can: give each its own run name. If `ui/src-tauri` changed since the last release, also run `(cd ui/src-tauri && cargo build --locked)`.

Every step of every journey has to pass:

- **The journey is wrong**, such as a label you missed in step 5: fix the feature file, commit it as in step 5, and run that journey again.
- **The app is wrong**, including unfinished work that step 3 missed: abort the release. Don't bump, open a pull request or tag. Report the feature, the failed step, its command and error, and the evidence folder. A release must not ship a regression, and fixing the app is the user's call. Switch back to main and keep the local release branch, so the journey updates from step 5 aren't lost, and name it in the report.
- **A step can't be reached**, such as one behind a hidden feature flag: report it as verify-capri says, and go on only if the map says it's expected.

Keep each journey's result and evidence folder for the report.

## 7. Bump the version

```sh
.claude/skills/release/scripts/bump-version.sh <version>
```

The script sets the version in `ui/package.json`, `ui/src-tauri/Cargo.toml` and `Cargo.lock`. It prints the changed files; expect those three. The Go backend has no version of its own: the app passes it as `CAPRI_VERSION`.

```sh
git add ui/package.json ui/src-tauri/Cargo.toml ui/src-tauri/Cargo.lock
git commit -m "Release v<version>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

## 8. Open the pull request and merge it

```sh
git push -u origin "release/v<version>"
gh pr create --base main --head "release/v<version>" --title "Release v<version>" --body "<body>"
```

The body says the version and the bump, lists the changes since the last release, and gives the verification results from step 6. End it with:

```
🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

Wait for its checks, in the background since CI takes about 10 minutes:

```sh
gh pr checks "release/v<version>" --watch --fail-fast
```

- **A check fails:** stop and report it as a failed release, with the check's name and error (`gh run view <id> --log-failed | tail -40`) and the pull request's URL. Don't fix the app, rerun the check or merge anyway: that's the user's call.
- **All checks pass:** first make sure main is still `$base`. The merge commit, which gets tagged, contains whatever main has when it merges, so a commit that reached main since step 1 would ship without being checked:

  ```sh
  [ "$(git ls-remote origin refs/heads/main | cut -f1)" = "$base" ]
  ```

  If main has moved, stop without merging. Report it as an aborted release, with the commits main gained and the pull request's URL, and tell the user to close the pull request and invoke the skill again to release from the new main.

  Otherwise, merge it with a merge commit, and delete the branch:

  ```sh
  gh pr merge "release/v<version>" --merge --delete-branch
  ```

  If GitHub refuses, such as when the branch needs a review, an update from main, or a merge method other than a merge commit, stop and report why, with the pull request's URL. Never pass `--admin` to get around a rule.

## 9. Tag the merge commit

Tag the commit the merge made on main, not your release commit. It's the commit CI runs on for main, and the release workflow waits for that run:

```sh
git fetch origin main --tags
merge=$(gh pr view "release/v<version>" --json mergeCommit --jq .mergeCommit.oid)
git tag -a "v<version>" -m "Capri <version>" "$merge"
git push origin "v<version>"
```

Then bring your main up to date: `git switch main && git pull --ff-only`.

## 10. Watch the release and report

```sh
sleep 15
gh run list --workflow release.yml --limit 3 --json databaseId,headBranch,url,status
```

Use the run whose `headBranch` is the new tag, and watch it until it finishes: `gh run watch <id> --exit-status`. It waits for CI on the merge commit first, which takes about 10 minutes, so run it in the background.

Report the release as a success only if the run succeeded, and as a failure otherwise. Tell the user:

- **Result:** success, failure, or aborted (step 3, 6 or 8).
- **The commit released:** `$base`.
- **The version**, and whether the bump was major, minor or patch, with the commits that decided it.
- **Verification:** each journey you ran and whether it passed, the journeys you added or changed in step 5, and anything you couldn't reach.
- **The pull request's URL.**
- **On success**, the release URL from `gh release view v<version> --json url --jq .url`.
- **On failure**, the failed job and its error, from `gh run view <id> --log-failed | tail -40`, and what it needs. For example, a signing secret error means the user has to fix the repository secrets. Don't change those yourself.

A failed release leaves the tag pushed. To retry the same version after a fix reaches main, the tag has to move to a new commit, which rewrites a published tag. Ask the user before deleting or moving it.
