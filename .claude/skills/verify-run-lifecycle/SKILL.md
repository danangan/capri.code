---
name: verify-run-lifecycle
description: Model-checks how Capri's task runs start, continue, get cancelled and end, between the worker and the API, with TLA+ and TLC. Use it whenever a change touches backend/src/capri/core/tasks/service.py, task_store.py, run_store.py or the task status in db_models.py, the worker loop in backend/src/capri/core/worker/worker.py, the runs table or its runs_unfinished index in backend/src/capri/core/db/schema.py, or the API's task cancel, retry, delete or disable routes, even for a small change to a SQL condition or the order of two store calls. Also use it to check whether a fix for one of its findings works.
---

# Verify the run lifecycle

The worker and the API are separate processes that change the same task and run rows in SQLite. A test runs the steps in the order someone wrote. This check runs every order of them, for two tasks (one one-time, one scheduled), with the worker being stopped, killed or restarted between any two database calls.

[model/RunLifecycle.tla](model/RunLifecycle.tla) is a small model of that code. Each action in it is one store call or transaction, and its comment names the function. [scripts/check.sh](scripts/check.sh) runs TLC on it once per property and variant, in about 15 seconds.

## The promises

| Property | In plain words | Harm when broken |
| --- | --- | --- |
| `OwnedTasksExist` | The worker never does work for a deleted task. | The agent keeps changing repos and opening pull requests for a task the user deleted, and its results go nowhere. |
| `RequestNotLost` | A pending run (a new one-time task, or **Retry**) starts, unless the user cancels, disables or deletes the task. | The user asked for a run and it silently never happens. The task shows **Cancelled** or its last result. |
| `UnfinishedRunsHaveAnOwner` | While the worker is up, it's doing every running or cancelling run, so each one ends. | The run shows **Cancelling** or **Running** until the app restarts, and the task can't be retried or deleted until then. |

## Findings

All three properties fail on the code as of the sync commit. Each was replayed against the real store functions.

1. **A deleted task can still be running** (`OwnedTasksExist`). The worker's `TaskStore.mark_started` clears `queued`, and its `RunStore.create_run` follows in a separate statement. A one-time task with no runs reads `cancelled` in between, so **Retry** is accepted and sets `queued` again. Once `create_run` inserts the run, `Task.status` says `pending` because `queued` is set. `delete_task` only refuses unfinished statuses, so it deletes the task and its run, while the worker carries on with the agent.
2. **A pending run can vanish** (`RequestNotLost`). The worker is killed (SIGKILL, crash, power loss) after `mark_started` and before `create_run`. `queued` is cleared and there's no run, so `recover_runs` and `start_next_run` find nothing to do. The same window also makes the next start fail: after finding 1's Retry, `mark_started` takes the task again, `create_run` hits `runs_unfinished`, and the Retry is lost.
3. **A cancelled waiting run hangs** (`UnfinishedRunsHaveAnOwner`). After a restart, interrupted runs wait for a free slot, so more of them than **Tasks at once** allows can wait, for example after lowering the setting. Cancelling one makes it `cancelling`. `_resume_next_run` only resumes `interrupted` runs, and only `recover_runs` at the next worker start ends `cancelling` ones.

Both windows in findings 1 and 2 last as long as one SQLite statement, so they're rare; finding 3 needs a lowered limit or a cancel in the moment after a start. The variants `fix_atomic_start` (`mark_started` and `create_run` in one transaction) and `fix_cancel_ends_waiting` (`cancel_task` ends an interrupted run at once, since no worker is doing it) make them pass in the model. Nobody has changed the code yet.

## Does a change touch this?

Yes if it changes any of these, including SQL conditions, the order of calls, or what a function does on failure:

| Code | Model |
| --- | --- |
| `TaskService.start_next_run`, `_resume_next_run`, `_start_run` | `WorkerResumesRun`, `WorkerMarksStarted`, `WorkerCreatesRun`, `WorkerChecksTask` |
| `TaskService.finish_run`, `interrupt_run`, `recover_runs` | `Finish`, `WorkerTerminated`, `WorkerStarts` |
| `TaskStore.mark_started`, `cancel_task`, `retry_task`, `delete_task`, `set_disabled`, `Task.status`, `list_startable_tasks` | `WorkerMarksStarted`, `UserCancels`, `UserRetries`, `UserDeletes`, `UserTogglesDisabled`, `Status` |
| `RunStore.create_run`, `update_run`, `interrupt_run`, `resume_run` | `WorkerCreatesRun`, `Finish`, `WorkerTerminated`, `WorkerResumesRun` |
| `Worker.start`, `_run_tasks`, `_do_run`, `_terminate`, `stop`, `_recover_runs`, `max_concurrent_runs`, `Config.max_interruptions` | `RunEnds`, `RunSeesCancel`, `RunAbandoned`, `WorkerTerminated`, `WorkerStopped`, `WorkerExits`, `WorkerStarts`, `HasSlot` |
| `runs_unfinished` in `db/schema.py` | the `run[t] \in Unfinished` branch of `WorkerCreatesRun` |

To see what changed since the model was last confirmed:

```sh
git diff <sync commit> -- backend/src/capri/core/tasks/service.py backend/src/capri/core/tasks/task_store.py backend/src/capri/core/tasks/run_store.py backend/src/capri/core/tasks/db_models.py backend/src/capri/core/worker/worker.py backend/src/capri/core/db/schema.py
```

Changes to logs, history, token usage, run context tools or the agent itself don't touch it.

## Run it

```sh
.claude/skills/verify-run-lifecycle/scripts/check.sh
```

It needs Java 11 or later. The first run downloads TLA+ tools 1.7.4 to `~/.cache/capri-formal/` and checks it against a pinned SHA-256; set `TLA2TOOLS_JAR` to use another copy of the same file. Each line is `ok` or `UNEXPECTED`, and it exits 1 on any `UNEXPECTED`.

The cases are the code (`finding` for each known finding), the two fixes (`pass`), and broken variants of the fixed code (`fail`). While the findings stand, a break in the code can't make a finding fail any more than it does, so the fixed variants are what catch it: a change that breaks recovery, delete or cancel makes a `pass` or `fail` line `UNEXPECTED`.

## When the code changed

1. Read the diff, and update each model action whose code changed, so the model says what the code now does. Keep one action per store call or transaction; if the change merges two calls into one transaction, merge their actions.
2. Run the check.
3. For every `UNEXPECTED` line, get the counterexample with `scripts/check.sh --trace <Property>` (the code with no switches). Read it with `/statechart`, which shows a violation as its shortest path in plain words.
4. Replay that path against the real functions, one store call per step, in a throwaway pytest test in `backend/tests/tasks` that uses `TaskStore` and `RunStore` on a temp database. Then delete the test.
   - It happens in the code: it's a bug. Report it with the steps in the code's words, and don't weaken the property or the model to make it pass.
   - It doesn't: the model is wrong. Fix the action that differs from the code, and say what you fixed.
5. If the change fixes a finding, make the code case expect `pass`, delete the finding above, and keep its fix switch only if a broken variant still uses it.
6. Once the model matches the code at the new commit, set the sync commit below to it.

## Scope

Checked: every interleaving of the actions above for one one-time and one scheduled task, **Tasks at once** of 1 or 2, up to 2 runs per task, and `maxInterruptions` of 2 instead of the default 6 (`0` disables the limit). 2 is the smallest bound where an interrupted run survives one restart and waits, which finding 3 needs. A pass covers that model at those bounds, not the whole app.

The model leaves out, or simplifies:

- `recover_runs` is one step. In the code the API can act between its statements, which is another way into finding 3.
- `_resume_next_run` resumes any interrupted run, not the oldest first.
- New runs only start while the worker is up. The code can start one just after a SIGTERM, before `_run_tasks` sees it.
- A run that times out after a SIGTERM, editing a task (`update_task`), and changes of schedule.
- Sandbox VMs, logs, history and token usage, and chats.
- One worker process at a time, as `process_lock` ensures.

## Coverage record

| Property | Covers |
| --- | --- |
| `OwnedTasksExist` | `_start_run`, `TaskStore.mark_started`, `retry_task`, `delete_task`, `Task.status`, `RunStore.create_run`, `_resume_next_run` |
| `RequestNotLost` | `TaskStore.mark_started`, `list_startable_tasks`, `RunStore.create_run`, `runs_unfinished`, `cancel_task`, `set_disabled`, `recover_runs` |
| `UnfinishedRunsHaveAnOwner` | `_resume_next_run`, `cancel_task`, `recover_runs`, `Worker._terminate`, `_do_run`, `max_concurrent_runs` |

Sync commit: `3ae5645`. The model was last confirmed to describe the code at this commit. Move it forward only after you've confirmed that the model describes the code at the new commit.
