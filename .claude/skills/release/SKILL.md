---
name: release
description: Cuts a new capri release. Reads the changes since the last release tag, picks the semantic version bump (major, minor or patch), sets the version in ui/package.json, the Tauri crate and the backend, commits, tags and pushes main and the tag, which makes GitHub Actions publish the signed DMG. Use whenever the user asks to release, ship, publish or tag a new version of capri, cut a beta or prerelease, or bump the app's version, even if they just say "new release" or "ship it".
---

# Release capri

Pushing a `v*` tag runs [release.yml](../../../.github/workflows/release.yml). It checks the tag matches `ui/package.json`'s version and that the commit is on main. Then it waits for CI on that commit, signs and notarizes the `.app` that CI built, and publishes a GitHub release with the DMG and GitHub's auto-generated notes. This skill prepares and pushes that tag.

The user has asked for the whole release without stopping for approval. Don't ask before pushing. Do stop and report if a check below fails, rather than working around it.

## 1. Check the starting point

```sh
git switch main
git fetch origin --tags
git status --porcelain
```

- **Uncommitted changes:** stop and say which files. A release ships only committed work, and the user decides what goes in.
- **Main is behind origin/main:** pull with `git pull --ff-only`. If main and origin/main have diverged, stop.
- **Commits ahead of origin/main:** these ship in the release too. Read them along with the rest in step 2.

## 2. Pick the version

Find the last release and read everything since it:

```sh
last=$(git describe --tags --abbrev=0 --match 'v*')
git log --format='%h %s%n%b' "$last"..HEAD
git diff --stat "$last"..HEAD
```

If there are no commits since `$last`, stop: there's nothing to release.

Read the diffs of the commits whose subject alone doesn't tell you what they change for users. Classify the release by the biggest change it ships to someone using or running the app:

- **Major: breaking change.** Users must do something, or they lose something, when they update. For example: a feature or setting is removed, saved settings or data aren't carried over, a required setup step is new, or an integration or API the app talks to needs a different configuration.
- **Minor: non-breaking change.** New features, or changes in how existing features behave, that work without users doing anything.
- **Patch: bug fixes only.** This includes releases that only fix bugs, update docs, change CI or tests, or refactor code.

A database upgrade that the app runs by itself isn't breaking, even though older versions can't open the upgraded database. The app backs up the database first, so users don't need to act.

Apply the bump to the last version, `X.Y.Z`:

| Change | New version |
| --- | --- |
| Major | `(X+1).0.0` |
| Minor | `X.(Y+1).0` |
| Patch | `X.Y.(Z+1)` |

If the user asks for a beta or prerelease, append `-beta.N`, such as `0.2.0-beta.1`. Use the next `N` after the existing tags for that version. A hyphen in the tag makes the GitHub release a prerelease. If the user names a version, use theirs.

Write down the bump and the commits that decided it. The report in step 5 needs them.

## 3. Bump, commit and tag

```sh
.claude/skills/release/scripts/bump-version.sh <version>
```

The script sets the version in `ui/package.json`, `ui/src-tauri/Cargo.toml` and `Cargo.lock`, and `backend/pyproject.toml` and `uv.lock`. It prints the changed files; expect those five. The backend gets the PEP 440 form of a prerelease, such as `0.2.0b1`.

```sh
git add ui/package.json ui/src-tauri/Cargo.toml ui/src-tauri/Cargo.lock backend/pyproject.toml backend/uv.lock
git commit -m "Release v<version>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git tag -a "v<version>" -m "capri <version>"
```

## 4. Push

```sh
git push --atomic origin main "v<version>"
```

Push main and the tag together. The release then finds CI's run for the release commit. A tag on a commit CI never ran on fails, as does a tag on a commit that was pushed together with later commits.

If the push is rejected because origin/main moved on, don't force it. Undo only your release, then rebase onto the new commits and pick the version again from step 2, since they may change the bump:

```sh
git tag -d "v<version>"
git reset --hard HEAD~1   # only the release commit: step 1 found no uncommitted changes
git pull --rebase
```

## 5. Watch and report

```sh
sleep 15
gh run list --workflow release.yml --limit 3 --json databaseId,headBranch,url,status
```

Use the run whose `headBranch` is the new tag. Watch it with `gh run watch <id> --exit-status`. It waits for CI, which takes about 10 minutes, so run it in the background.

When it finishes, tell the user:

- **The version**, and whether the bump was major, minor or patch, with the commits that decided it.
- **On success**, the release URL from `gh release view v<version> --json url --jq .url`.
- **On failure**, the failed job and its error, from `gh run view <id> --log-failed | tail -40`, and what it needs. For example, a signing secret error means the user has to fix the repository secrets. Don't change those yourself.

A failed release leaves the tag pushed. To retry the same version after a fix on main, the tag has to move to a new commit, which rewrites a published tag. Ask the user before deleting or moving it.
