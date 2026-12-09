---
name: verify-vm-cleanup
description: Checks that loom.code's sandbox VMs still get deleted after crashes, restarts, cancels and deletes, using a TLA+ model and crash tests of the real code. Use when changing the worker, the API's chat replies, sandbox creation or deletion, how runs or replies start and end in the database, or how the worker and API stop.
---

# Verify VM cleanup

**Property (`NoForgottenVM`):**

- While a run's VM exists, either the database still says the run is unfinished (running, cancelling or interrupted), so the next worker will find it, or a worker has it on its list to delete.
- While a chat's VM exists, a running API holds the chat's agent, which deletes it when the agent is retired: after the reply fails, after an hour unused, when the chat is deleted, or when the API stops.

**Harm:** otherwise, the app shows the work as ended, but nothing will look for its VM. The VM can keep using memory, and its commands can continue, including a `git push`. A later reply in that chat fails, since it can't create the chat's VM again. The user can delete other VMs with `cleanup-sandboxes --delete`, but only if they're stopped, unused for 24 hours by default, and not for a saved chat or an unfinished run. It doesn't delete a running VM.

## Does my change matter?

Yes, if it changes anything in [coverage.json](coverage.json). Paths there are in `backend/src/loom_code`. The check lists changes since `sync_commit`, including uncommitted ones, but ignores comments and formatting. A moved or renamed function counts as changed.

Also review the model if you add another way to create or delete a VM, end or delete a run or reply, or start or stop a worker or API. The check can't detect new functions.

## Run

Requires macOS, Java 11+, the [backend's packages](../../../backend/README.md) (`cd backend && uv sync`) and the sync commit in Git. From the repo root:

```sh
backend/.venv/bin/python .claude/skills/verify-vm-cleanup/scripts/check.py
```

It takes about 5 minutes. The first run downloads TLC 1.7.4 and checks its SHA-256. To check another copy of `backend/src`, add `--source <folder>`.

1. **Coverage:** compares the covered code with the sync commit.
2. **Model:** checks [VmCleanup.tla](model/VmCleanup.tla) with [baseline.cfg](model/baseline.cfg), the known finding, the known bug and eleven broken versions. The broken versions must fail, which shows that the property can catch them. The bug must fail until it's fixed.
3. **Real code:** [crash_test.py](scripts/crash_test.py) kills the real worker and API after each database commit, and before and after each sandbox `limactl` command. Another worker and API then start, and no VM may be left. It also stops each of them during a clone as the app does, and tests the known finding. Replies are sent to `POST /chats`, as the UI sends them. It uses temporary databases and home folders with a fake `limactl`, and stops if it would use the real one.

| Exit code | Meaning |
| --- | --- |
| 0 | Only the known findings failed, and the covered code is unchanged. **This doesn't mean the code is free of bugs.** |
| 1 | A known bug still happens, something else failed, a known finding no longer happens, or a check couldn't run. |
| 2 | Only the known findings failed, but the covered code changed. The model needs a review. |

The configs and full output are in `results/`, which Git ignores. The next run replaces them.

## Read the results

Read every model result with the `/statechart` skill, using `VmCleanup.tla` and the check's config in `results/`. It shows how each violation happens in plain words, or a chart if the check passes and the model is small enough. If it isn't installed, or you can't start it, ask the user to run it. Until then, use the steps that the check prints, and match each one to the code named above it in the model.

To tell a bug from a modeling error, compare the model with the real code:

- **`NEW` in the real code:** start with that crash point. The name has the scenario, the process that was killed, and where. If its steps are possible in the app, it's a bug, even if the model passes. The model is then missing something.
- **Only the model fails:** check that each step in the counterexample is possible, and is one transaction, command or process change in the code. Reproduce it in `crash_test.py`. Treat the model as wrong until you do, or can show why that isn't possible.
- **`CHANGED`:** a finding may be fixed, or its crash point may have been renamed or removed. Check which before updating anything.
- **The crash test failed to run:** it may depend on something that was renamed, such as `task.create`. Fix the test without replacing any covered code.

Report bugs with their steps in the code. Don't weaken `NoForgottenVM`, add assumptions or add to the known findings to make the check pass. Only change product code if the user asked you to.

## Known findings and bugs

They happen in the real code with the fake `limactl`, but haven't been tried with real VMs. The user hasn't chosen to accept or fix them.

1. **`late-command` (finding):** the worker dies on its own, such as when it runs out of memory, during `limactl clone`, and the clone continues. The next worker discards the run's VM, continues the run and finishes it, then the clone finishes and leaves a VM. The same happens to the API, which is also covered by the bug below. Stopping them as the app does is safe: on SIGTERM, the worker kills its process group, which includes the clone, and the API retires its agents, which wait for the clone. The real `limactl` might stop when it can't write its output, which hasn't been tested.
2. **`api-crash` (bug, since fd7f926 "Refactor agent structure"):** the API dies on its own after a reply's `limactl clone`, such as when it runs out of memory. Only the API's memory knew about the chat's VM, and no API looks for it when it starts, so it's left running. A later reply in that chat can't clone onto it, so it fails. Before fd7f926, the API claimed replies in the database and cleaned up after interrupted ones when it started.

Each has its own setting in the model, which is off in `baseline.cfg`. This way, it doesn't hide other problems. `BUGS` and `known_bug` in [check.py](scripts/check.py) make the check fail until the bug is fixed.

## Scope

- **Model:** every order of steps for two runs, one chat, two workers and two APIs, with any number of restarts. A worker stopped during a run marks it interrupted, and the next worker continues it in the same run. Each run creates at most one VM at a time. A chat replies once at a time, in one API, and its agent creates at most one VM. A retry is like another run. `cleanup-sandboxes` can delete any VM at any time, which allows more than its real checks do. The baseline has about 170,000 states.
- **Real code:** one crash at each point in thirteen scenarios: a successful run, a failed run, a cancelled run, a run that times out, a run that can't stop its VM, a run when the worker is stopped, a reply, a failed reply, a stopped reply, a reply that can't stop its VM, a reply when the app quits, and startup after a worker or API was killed during its work. That is about 130 crash points. It doesn't try every order or combination of crashes.
- **The baseline assumes:** the known finding and bug don't happen. **All checks assume:**
  - `limactl delete --force` always works. If it fails, the code logs the error and continues, so a VM can be left.
  - `cleanup-sandboxes` uses the app's database. With another one, it can delete the VM of unfinished work, and the agent could then create a second one, which the model doesn't allow.
  - SQLite transactions and file locks work, including after a crash, and the Mac doesn't lose power.
  - A worker's lock is released when it dies.
  - A clone either creates a VM that can be deleted or leaves nothing, and killing the worker's process group stops its clone.
- **Not covered:** whether `cleanup-sandboxes` keeps VMs and folders that are in use (`test_cleanup_sandboxes.py` covers that), running it in the crash tests, real Lima VMs, commands inside a VM, building the base VM, running without the sandbox, later replies in the same chat, two APIs replying in the same chat, database upgrades, PyInstaller and the Tauri app. The property also doesn't say how soon a VM is deleted.
- The crash test replaces the LLM and DeepEval's tracing. It uses the real `ensure_sandbox`, `agent_context` and `AgentContext`, but not `TaskAgent.start` or `ChatAgent.reply`. Review changes to those by hand.

## Update it

For an intended change to covered code:

1. Read the change, and update the matching step in `VmCleanup.tla`. Keep the comment that names its code. Split a step if the code now does it in more than one transaction or command.
2. If it adds a safeguard, such as the lock that `ensure_sandbox` and `AgentContext.close` share, add a broken version without it to the model and to `BROKEN` in [check.py](scripts/check.py). It must fail. Remove a broken version only if its safeguard no longer exists.
3. Update `crash_test.py` if there are new kinds of steps that it should stop at. Update `coverage.json` if code was added, moved or renamed.
4. If a known finding is fixed, make the fix the model's normal behavior. Remove the finding's setting, so that the model always allows what caused it. Also remove its entries from `FINDINGS` or `BUGS`, and from `KNOWN_CRASHES` or `known_bug`. Add a broken version with the old behavior, then update [Known findings](#known-findings-and-bugs).
5. Run the check. Apart from coverage, everything must be as expected.
6. After the change is committed, compare every covered function with the model. **Only once you've confirmed that the model describes the code at that commit**, set `sync_commit` to its full hash. Run the check again, which must exit with 0, or with 1 for only the known bugs. Never change `sync_commit` just to get rid of exit code 2.

`/maintain-formal-verification-skill` can help if earlier changes were made without this check.
