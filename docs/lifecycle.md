# Chat and task lifecycle

The states a chat, a task and their sandbox VMs move through, and what moves them. Components and tables are in [architecture.md](architecture.md).

## Chat

A chat's state is the status of its last reply ([chats/dto.py](../backend/src/capri/core/chats/dto.py)). `replying` is held only in the API's memory. The other states are stored on the reply's `chat_messages` row, written with the user's message when the reply ends.

```mermaid
stateDiagram-v2
  state "waiting for input" as idle {
    success
    failed
    interrupted
  }

  [*] --> replying: new chat (first message)

  replying --> success: agent answers
  replying --> failed: agent error
  replying --> failed: user clicks Stop
  replying --> interrupted: app quits

  idle --> replying: user sends a message
  failed --> replying: Retry
  interrupted --> replying: Retry
  idle --> idle: change model or repos
  idle --> [*]: delete
  replying --> [*]: delete
```

| Case | Result | Code |
| --- | --- | --- |
| New chat or new message | `replying`. A second message while replying gets `409`. | [router/chats.py](../backend/src/capri/core/api/router/chats.py) |
| Agent answers | `success`. History is updated; after the first reply a title is written. | `ChatService.reply` in [chats/service.py](../backend/src/capri/core/chats/service.py) |
| Agent error (LLM, bad settings) | `failed` with the redacted error | same |
| User clicks **Stop** | The UI aborts the request; the reply is saved as `failed` with `The reply was stopped` | [liveReplies.ts](../ui/src/lib/liveReplies.ts), `ChatService.reply` |
| User closes the chat page | Nothing changes. The reply keeps streaming in the background. | [liveReplies.ts](../ui/src/lib/liveReplies.ts) |
| App quits or updates | While a task run is `running` or `cancelling`, or a reply is in flight, the app asks the UI to warn first (`GET /status`), and goes no further if the user cancels. Once the user confirms, or nothing is running, it sends SIGTERM to the API and waits up to 10 seconds. The API saves the reply as `interrupted`, then waits up to 5 seconds for requests to finish. | `ChatService.interrupt`, [api.py](../backend/src/capri/core/api/api.py), [api.rs](../ui/src-tauri/src/sidecar/api.rs) |
| API crashes | Nothing is saved: the user's message and the partial reply are lost, and the chat keeps its previous state. A new chat that crashes on its first reply is left with no messages. | |
| **Retry** | Sends the last user message again | [Chat.tsx](../ui/src/components/chat/Chat.tsx) |
| Change model or repos | State unchanged. The agent and its sandbox VM are replaced at the next reply. | `ChatService._get_agent` |
| Agent creates a task | The chat asks the user to confirm the action and its fields first. Only a confirmation saves the task as `pending` (one-time) or `scheduled`, as `POST /tasks` saves it. A cancellation applies nothing and the reply carries on. | `create_task` in [tasks/task_tools.py](../backend/src/capri/core/tasks/task_tools.py), `ChatService._make_confirm` |
| Agent edits a task | The chat asks the user to confirm the action and its fields first. Only a confirmation saves the fields it passes and keeps the rest, as `PATCH /tasks/{task_id}` saves them. A rejected field or a cancellation changes nothing, and the result goes back to the agent. | `edit_task` in the same file |
| Delete | Deletes the chat and its sandbox. While `replying`, the reply stops without being saved, and deletes the sandbox once it has, so its commands aren't using it. | `ChatService.delete_chat` |

A chat's sandbox VM stops when its agent is retired: after a failed reply, an hour unused, a model or repo change, or the app quitting. Its workspace folder lasts until the chat is deleted.

A pull request the chat's agent opens ends with a signature naming the chat, `Chat: [9c8b7](capri://chats/{chat id})` under `Authored by: Capri`, so a reader can open the chat it came from ([signature.py](../backend/src/capri/core/agent/signature.py)). The id is the chat's, which doesn't change as the chat goes on, so every pull request from its replies carries the same one. With `Task/Chat info in Pull Request` off in Settings → GitHub, the signature is `Authored by: Capri` alone, with no chat id (`github.signature_ids`).

## Task

A task's status isn't stored. It's derived from its `queued` flag and its latest run (`Task.status` in [db_models.py](../backend/src/capri/core/tasks/db_models.py)):

1. `queued` → `pending`.
2. Otherwise the latest run's status.
3. Otherwise `scheduled` if it has a schedule, `cancelled` if not.

`GET /tasks` uses the same rules. When a status filter is present, the list/count joins the latest run per task (windowed) instead of evaluating a correlated scalar subquery per task row.

### Runs

```mermaid
stateDiagram-v2
  state "finished" as done {
    success
    failed
    cancelled
  }

  [*] --> pending: new one-time task
  [*] --> scheduled: new scheduled task

  pending --> running: worker picks it up
  scheduled --> running: schedule is due
  pending --> cancelled: Cancel (no runs yet)

  running --> success: agent finishes
  running --> failed: error, timeout or no model
  running --> cancelling: Cancel
  running --> interrupted: worker stops or crashes
  cancelling --> cancelled: agent's next step
  interrupted --> running: worker restarts
  interrupted --> cancelling: Cancel
  interrupted --> failed: CAPRI_MAX_INTERRUPTIONS interruptions (6 by default)

  done --> pending: Retry / Run again
  done --> running: schedule is due
```

| Case | Result | Code |
| --- | --- | --- |
| New task | `pending` if one-time, `scheduled` if scheduled | `TaskStore.create_task` |
| Worker picks the next run | `running`. Interrupted runs first, then due scheduled tasks, then pending ones, until as many are going as `Settings → General`'s **Tasks at once** allows (1 to 10). It checks every 60 seconds when it's below the limit and has nothing to start. | `TaskService.start_next_run`, `Worker._run_tasks` |
| Agent finishes | `success` | `Worker._do_run` in [worker.py](../backend/src/capri/core/worker/worker.py) |
| Agent error, timeout, or no model | `failed` | same |
| Cancel while `pending` | Leaves the queue. Goes back to the last run's status, or `cancelled` if it never ran. | `TaskStore.cancel_task` |
| Cancel while `running` | `cancelling`, then `cancelled` once the agent finishes its current step | `TaskStore.cancel_task`, `TaskService.finish_run` |
| Cancel while `interrupted` | `cancelling`, then `cancelled` when the worker next starts | `TaskService.recover_runs` |
| App quits, updates, logout or shutdown | The app warns first if a run is `running` or `cancelling`, as for chat above, and leaves everything alone if the user cancels. Otherwise it removes the launchd agent, which sends the worker SIGTERM, and waits up to 5 seconds before SIGKILL: `interrupted`. It continues when the app opens again. | `Worker._terminate`, `TaskService.interrupt_run`, [worker.rs](../ui/src-tauri/src/sidecar/worker.rs) |
| Worker crashes | Stays `running` until launchd restarts the worker, which marks it `interrupted` and continues it | `Worker._recover_runs` |
| Worker restarts | `interrupted` → `running`. The old sandbox is stopped and kept, and the run continues from the messages saved after its last step with its full timeout. | `TaskService.recover_runs`, `resume_messages` in [task.py](../backend/src/capri/core/agent/task.py) |
| Interrupted `CAPRI_MAX_INTERRUPTIONS` times (6 by default; 0 disables the limit) | `failed` | `TaskService.recover_runs` |
| **Retry** / **Run again** | `pending`. Refused while pending, unfinished or disabled. | `TaskStore.retry_task` |
| **Disable** / **Enable** (scheduled only) | Status unchanged. A disabled task is never due, and leaves the queue. A run in progress continues. | `TaskStore.set_disabled` |
| Delete | Refused with `409` while `running`, `cancelling` or `interrupted` | `TaskStore.delete_task` |
| A run records tokens, or ends | The task's cached all-runs totals are dropped, so `GET /tasks/{id}/tokens` sums its runs again at the next read. The task page refreshes those totals with the task/run refresh, so the figure catches up when the run ends instead of when the cache's hour is up. | `TaskService.add_usage`, `TaskService.finish_run` |

Each run gets a new sandbox, named after the run's id, which stops when the run ends.

A run has a page of its own, at `#/tasks/{task}/runs/{run}`, so a link can point at one ([useHashRoute.ts](../ui/src/hooks/useHashRoute.ts)). It reads the run from `GET /runs/{id}`, which returns the task it belongs to, so the page works whether the task in its link is the right one or not. A run that's unfinished is polled until it ends, and one that has ended isn't, since its result and logs can't change. `#/runs/{run}` is the same page with no task in the link, which is what a `capri://run/{id}` link opens.

A pull request a run opens ends with a signature naming the task and the run, `Task: [1b9d6](capri://tasks/{task id})` and `Run: [3f2a7](capri://runs/{run id})` under `Authored by: Capri`, so a reader can tell which run made it and open either page ([signature.py](../backend/src/capri/core/agent/signature.py)). A resumed run keeps the signature it started with, and a retry is a new run with its own. With `Task/Chat info in Pull Request` off in Settings → GitHub, the signature is `Authored by: Capri` alone, with no task or run id (`github.signature_ids`). Nothing enforces it: the prompt says to end a pull request with it, as it says where the branch and the draft go.

A `capri://task/{id}`, `capri://run/{id}` or `capri://chat/{id}` link opens that page, or asks the open app to ([DeepLink.tsx](../ui/src/components/app/DeepLink.tsx)). It's the page that reads the id, so a link to a task, run or chat that no longer exists, such as a deleted one, shows `Task not found`, `Run not found` or `Chat not found` rather than doing nothing. The pages don't need the task, run or chat to exist to open.

Both the link and the hash are untrusted text, so neither decodes an id outside a guard: `parseDeepLink` returns `null` for a link whose percent-escape is malformed, such as `capri://task/task%`, which `DeepLink` reports as a link it can't open, and `useHashRoute` falls back to a new task for a hash whose escape is malformed, such as `#/tasks/%E0%A4%A`, as it already does for a hash it can't read. A `decodeURIComponent` that threw there would escape the render, and the app has no error boundary, so the window would go blank ([deepLink.ts](../ui/src/lib/deepLink.ts), [useHashRoute.ts](../ui/src/hooks/useHashRoute.ts)).

### Changing a task's type

Editing (`PATCH /tasks/{id}`, `TaskStore.update_task`) replaces the schedule and recomputes `next_run_at`, but never changes `queued`. So a change of type keeps the current status, with these exceptions:

```mermaid
stateDiagram-v2
  state "scheduled task" as S {
    s_scheduled: scheduled (no runs)
    s_done: finished
    s_pending: pending
  }
  state "one-time task" as O {
    o_cancelled: cancelled (no runs)
    o_done: finished
    o_pending: pending
  }

  s_scheduled --> o_cancelled: remove schedule
  s_done --> o_done: remove schedule
  s_pending --> o_pending: remove schedule
  o_cancelled --> s_scheduled: add schedule
  o_done --> s_done: add schedule
  o_pending --> s_pending: add schedule
```

| Edit | While | Result |
| --- | --- | --- |
| Scheduled → one-time | `scheduled`, never run | `cancelled`. It doesn't run until **Retry**. |
| | finished | Keeps the last run's status and doesn't run again until **Retry**. |
| | `pending` | Still runs once. |
| | disabled | Becomes enabled: a one-time task can't be disabled. |
| One-time → scheduled | `cancelled`, never run | `scheduled`, runs when due |
| | finished | Keeps the last run's status, runs when due |
| | `pending` | Runs once now, then when due |
| Either way | `running` or `cancelling` | The run continues with the fields it started with. The new schedule applies when it ends. |
| | `interrupted` | The continued run uses the edited fields. |

An edit from a chat's agent goes through the same validation as the task page, so it can't set a task's status, pin or disabled state; those keep their own actions. The agent sees a rejected field's message and can fix it.

A chat's agent reads tasks too: `list_tasks`, `get_task`, `list_task_runs`, `get_task_run`, `get_task_run_logs` and `search_task_run_logs` show it the workspace's tasks, their runs and a run's logs, and let it search a run's logs for text, so it can answer follow-up questions about a task it set up. They only read, so a chat can't start, cancel, edit or delete a task through them, and a task run gets the same tools without the ones that change a task.

A new schedule must be one the task form offers (`check_cron`). A task saved earlier with another, such as every 2 weeks, keeps it when it's edited.

A schedule's time zone is the one the request sends, or `UTC` when it sends none or an empty string (`normalize_timezone`). A whitespace-only or unknown zone is rejected with `422`. A scheduled task is never stored with an empty `timezone`.

## Sandbox VM

With the sandbox on, each chat and each task run gets its own Lima VM, cloned from a shared base VM. The VM is named after the chat's or run's id and has only its workspace folder mounted. Naming, mounts and commands are in [architecture.md](architecture.md#lima-provider). With the sandbox off there is no VM, only the workspace folder.

```mermaid
stateDiagram-v2
  [*] --> none: chat or run starts
  none --> creating: first command
  creating --> ready: clone and start succeed
  creating --> failed: clone or start fails
  ready --> ready: run_command
  ready --> stopped: a task run ends (Stop)
  failed --> stopped: a task run ends (Stop)
  ready --> deleted: a chat agent is retired (Discard)
  failed --> deleted: a chat agent is retired (Discard)
  ready --> left: process killed
  left --> stopped: next worker start (runs)
  stopped --> ready: the run continues (Create starts it again)
  stopped --> deleted: unused for 24 hours (cleanup worker), chat delete, or cleanup-sandboxes
  left --> deleted: chat delete, or cleanup-sandboxes
  none --> [*]: work ends without a command
  deleted --> [*]
```

| Case | Result | Code |
| --- | --- | --- |
| Chat or run starts | No VM yet. The agent gets an `AgentContext` with the chat's or run's id. | `agent_context` in [context.py](../backend/src/capri/core/agent/context.py) |
| First command | Creates the workspace folder, gets the base VM (building it first if needed), clones it and starts the clone. One creation per context, even with parallel tool calls. `sandbox_created` is set before creating, so a failed start is still cleaned up. | `ensure_sandbox` in [tools/sandbox.py](../backend/src/capri/core/agent/tools/sandbox.py), `LimaSandboxProvider.create` in [lima.py](../backend/src/capri/core/sandbox/lima.py) |
| Clone or start fails | The tool call returns the error. The VM is deleted when the work ends, like a ready one. | same |
| Command | `limactl shell` in the running VM. git and gh commands run here as written, without the credentials `run_github_command` and `run_gh_command` add. | `LimaSandboxProvider.run_command` in [lima.py](../backend/src/capri/core/sandbox/lima.py) |
| Git command | The tool refuses a push it must not allow, then rewrites only the git invocations of the command and runs it unchanged otherwise (`add_creds`). A refused command never reaches the VM. | `run_github_command` in [tools/git.py](../backend/src/capri/core/agent/tools/git.py), [`git/shell.py`](../backend/src/capri/core/git/shell.py) |
| Work ends | `limactl stop`. The VM and the workspace folder stay. No new VM can start for the context after. | `AgentContext.close`, `LimaSandboxProvider.stop` |
| Task run ends (any status) | Its VM is stopped and kept, so the run's data is still there for a retry or a run that continues. `create` starts that VM again rather than cloning a new one. | `TaskAgent` closes its context with `retain_sandbox` |
| Chat agent retired | Its VM is deleted: after a failed reply, an hour unused, a model or repo change, or the API stopping. The next reply starts a new one, and the workspace folder carries over. | `retire` in [chats/service.py](../backend/src/capri/core/chats/service.py) |
| Chat deleted | VM deleted in any state, then the workspace folder | `delete_sandbox` in [provider.py](../backend/src/capri/core/sandbox/provider.py) |
| Worker or API killed before `Stop` finishes | The VM is left behind, possibly running. The next worker stops interrupted and crashed runs' VMs before continuing them, keeping them. A chat's is deleted with the chat. | `Worker._recover_runs`, `stop_sandbox` |
| A task's VM stopped for 24 hours | The cleanup worker deletes it and its folder. It scans when it starts and then every hour, and skips saved chats and unfinished runs. | [cleanup.py](../backend/src/capri/core/sandbox/cleanup.py), [worker/cleanup.py](../backend/src/capri/core/worker/cleanup.py) |
| Left behind otherwise | `cleanup-sandboxes --delete` deletes VMs that are missing or stopped and unused for 24 hours, with their folders, skipping saved chats and unfinished runs. | [cleanup.py](../backend/src/capri/core/sandbox/cleanup.py) |

### Base VM

The base VM is never started for work, only cloned. Its name includes a hash of [base.yaml](../backend/src/capri/core/sandbox/base.yaml), so a new template means a new base VM.

```mermaid
stateDiagram-v2
  [*] --> building: first clone, no base VM for this template
  building --> stopped: provisioned and checked, then stopped and renamed
  building --> [*]: fails (deleted)
  stopped --> stopped: cloned for each sandbox
  stopped --> [*]: a newer template is built
```

| Case | Result | Code |
| --- | --- | --- |
| No base VM for the current template | Built as `<namespace>-base-building` under a file lock, so only one process builds it while the others wait. Started with a 30-minute timeout, checked, stopped and renamed. | `get_base_vm`, `BaseVM._build` in [base_vm.py](../backend/src/capri/core/sandbox/base_vm.py) |
| Build fails | The building VM is deleted, and the first command gets the error. The next first command tries again. | `BaseVM._build` |
| New template built | Base VMs of older templates are deleted | `get_base_vm` |
| Builder killed | The building VM is left. It's deleted by the next build, or by the next discard of a sandbox when no build is running. | `discard_unfinished_build` |

## Open questions

- **Stop** saves a chat reply as `failed`, the same as an error, and there's no server-side way to stop a reply.
- An API crash loses the user's message, since it's only saved with the reply.
- Removing the schedule from a task that never ran shows it as `cancelled`, though the user cancelled nothing.
- A continued run reads the task's current fields, and gets its full timeout again.
