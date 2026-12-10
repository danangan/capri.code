# Chat and task lifecycle

The states a chat and a task move through, and what moves them. Components and tables are in [architecture.md](architecture.md).

## Chat

A chat's state is the status of its last reply ([chats/dto.go](../backend-go/pkg/chats/dto.go)). `replying` is held only in the API's memory. The other states are stored on the reply's `chat_messages` row, written with the user's message when the reply ends.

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
```

| Case | Result | Code |
| --- | --- | --- |
| New chat or new message | `replying`. A second message while replying gets `409`. | [router/chats.go](../backend-go/pkg/api/router/chats.go) |
| Agent answers | `success`. History is updated; after the first reply a title is written. | `ChatService.stream` in [chats/service.go](../backend-go/pkg/chats/service.go) |
| Agent error (LLM, bad settings) | `failed` with the redacted error | same |
| User clicks **Stop** | The UI aborts the request; the reply is saved as `failed` with `The reply was stopped` | [liveReplies.ts](../ui/src/lib/liveReplies.ts), `ChatService.stream` |
| User closes the chat page | Nothing changes. The reply keeps streaming in the background. | [liveReplies.ts](../ui/src/lib/liveReplies.ts) |
| App quits or updates | The app sends SIGTERM to the API and waits up to 10 seconds. The API saves the reply as `interrupted`, then waits up to 5 seconds for requests to finish. | `ChatService.Interrupt`, [api.go](../backend-go/pkg/api/api.go), [api.rs](../ui/src-tauri/src/sidecar/api.rs) |
| API crashes | Nothing is saved: the user's message and the partial reply are lost, and the chat keeps its previous state. A new chat that crashes on its first reply is left with no messages. | |
| **Retry** | Sends the last user message again | [Chat.tsx](../ui/src/components/chat/Chat.tsx) |
| Change model or repos | State unchanged. The agent and its sandbox VM are replaced at the next reply. | `ChatService.getAgent` |
| Delete | Deletes the chat and its sandbox. Refused with `409` while `replying`. | `ChatService.DeleteChat` |

A chat's sandbox VM stops when its agent is retired: after a failed reply, an hour unused, a model or repo change, or the app quitting. Its workspace folder lasts until the chat is deleted.

## Task

A task's status isn't stored. It's derived from its `queued` flag and its latest run ([task_store.go](../backend-go/pkg/tasks/task_store.go), `statusExpr`):

1. `queued` → `pending`.
2. Otherwise the latest run's status.
3. Otherwise `scheduled` if it has a schedule, `cancelled` if not.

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
  interrupted --> failed: more than 3 interruptions

  done --> pending: Retry / Run again
  done --> running: schedule is due
```

| Case | Result | Code |
| --- | --- | --- |
| New task | `pending` if one-time, `scheduled` if scheduled | `TaskStore.CreateTask` |
| Worker picks the next run | `running`. Interrupted runs first, then due scheduled tasks, then pending ones, until as many are going as `Settings → General`'s **Tasks at once** allows (1 to 5). It checks every 60 seconds when it's below the limit and has nothing to start. | `TaskService.StartNextRun`, `Worker.runTasks` |
| Agent finishes | `success` | `Worker.doRun` in [worker.go](../backend-go/pkg/worker/worker.go) |
| Agent error, timeout, or no model | `failed` | same |
| Cancel while `pending` | Leaves the queue. Goes back to the last run's status, or `cancelled` if it never ran. | `TaskStore.CancelTask` |
| Cancel while `running` | `cancelling`, then `cancelled` once the agent finishes its current step | `TaskStore.CancelTask`, `TaskService.FinishRun` |
| Cancel while `interrupted` | `cancelling`, then `cancelled` when the worker next starts | `TaskService.RecoverRuns` |
| App quits, updates, logout or shutdown | The app removes the launchd agent, which sends the worker SIGTERM, and waits up to 5 seconds before SIGKILL: `interrupted`. It continues when the app opens again. | `Worker.terminate`, `TaskService.InterruptRun`, [worker.rs](../ui/src-tauri/src/sidecar/worker.rs) |
| Worker crashes | Stays `running` until launchd restarts the worker, which marks it `interrupted` and continues it | `Worker.recoverRuns` |
| Worker restarts | `interrupted` → `running`. The old sandbox is deleted, and the run continues from the messages saved after its last step with its full timeout. | `TaskService.RecoverRuns`, `resumeMessages` in [task.go](../backend-go/pkg/agent/task.go) |
| Interrupted more than 3 times | `failed` | `TaskService.RecoverRuns` |
| **Retry** / **Run again** | `pending`. Refused while pending, unfinished or disabled. | `TaskStore.RetryTask` |
| **Disable** / **Enable** (scheduled only) | Status unchanged. A disabled task is never due, and leaves the queue. A run in progress continues. | `TaskStore.SetDisabled` |
| Delete | Refused with `409` while `running`, `cancelling` or `interrupted` | `TaskStore.DeleteTask` |

Each run gets a new sandbox, named after the run's id, which stops when the run ends.

### Changing a task's type

Editing (`PATCH /tasks/{id}`, `TaskStore.UpdateTask`) replaces the schedule and recomputes `next_run_at`, but never changes `queued`. So a change of type keeps the current status, with these exceptions:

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

## Open questions

- **Stop** saves a chat reply as `failed`, the same as an error, and there's no server-side way to stop a reply.
- An API crash loses the user's message, since it's only saved with the reply.
- Removing the schedule from a task that never ran shows it as `cancelled`, though the user cancelled nothing.
- A continued run reads the task's current fields, and gets its full timeout again.
