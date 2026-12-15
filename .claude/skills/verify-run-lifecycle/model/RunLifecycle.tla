---------------------------- MODULE RunLifecycle ----------------------------
(***************************************************************************)
(* How a task's runs start, continue and end, between the worker process   *)
(* (backend/src/capri/core/worker/worker.py) and the API                   *)
(* (core/api/router/tasks.py), which share the SQLite database through     *)
(* core/tasks. Each action is one database statement or transaction in     *)
(* the code, named in its comment, so the API can act between any two of   *)
(* the worker's.                                                           *)
(*                                                                         *)
(* A task's status is computed as in Task.status (db_models.py): pending   *)
(* if queued, otherwise its latest run's status. Only the latest run       *)
(* matters to it, and runs_unfinished (db/schema.py) allows one            *)
(* unfinished run per task, so the model keeps the latest run's status.    *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    OneTime,          \* tasks without a schedule
    Scheduled,        \* tasks with one
    Limits,           \* values of Settings -> General -> Tasks at once
    MaxInterruptions, \* Config.max_interruptions (6 by default; 0 disables it)
    MaxStarts,        \* model bound: runs started per task
    Switches          \* {} is the code. Others are broken or fixed variants.

Tasks == OneTime \cup Scheduled
Unfinished == {"running", "cancelling", "interrupted"}

VARIABLES
    exists,        \* the tasks row exists
    queued,        \* tasks.queued
    disabled,      \* tasks.disabled
    due,           \* tasks.next_run_at <= now
    run,           \* the latest run's runs.status, or "none"
    interruptions, \* its runs.interruptions
    starts,        \* runs created for the task (model bound only)
    requested,     \* history: a queued run nobody has started or withdrawn
    worker,        \* "up", "stopping" or "down"
    owned,         \* runs a _do_run thread is doing: Worker._track
    ctxCancelled,  \* owned runs _terminate() interrupted, then killed
    pc,            \* where start_next_run is: "idle", "marked" or "created"
    pcTask,        \* the task it's starting
    limit          \* the current Tasks at once

vars == <<exists, queued, disabled, due, run, interruptions, starts, requested,
          worker, owned, ctxCancelled, pc, pcTask, limit>>

Status(t) ==
    IF queued[t] THEN "pending"
    ELSE IF run[t] = "none"
         THEN IF t \in OneTime THEN "cancelled" ELSE "scheduled"
         ELSE run[t]

HasSlot == Cardinality(owned) < limit

Init ==
    /\ exists = [t \in Tasks |-> TRUE]
    \* create_task queues a one-time task
    /\ queued = [t \in Tasks |-> t \in OneTime]
    /\ disabled = [t \in Tasks |-> FALSE]
    /\ due = [t \in Tasks |-> FALSE]
    /\ run = [t \in Tasks |-> "none"]
    /\ interruptions = [t \in Tasks |-> 0]
    /\ starts = [t \in Tasks |-> 0]
    /\ requested = [t \in Tasks |-> t \in OneTime]
    /\ worker = "up"
    /\ owned = {}
    /\ ctxCancelled = {}
    /\ pc = "idle"
    /\ pcTask = CHOOSE t \in Tasks : TRUE
    /\ limit \in Limits

(* ---------------------------- Worker ---------------------------------- *)

\* finish_run: RunStore.update_run only ends an unfinished run, then
\* TaskStore.reschedule skips times that passed during it
Finish(t, status) ==
    /\ IF run[t] \in Unfinished
         THEN /\ run' = [run EXCEPT ![t] = status]
              /\ due' = [due EXCEPT ![t] = FALSE]
         ELSE UNCHANGED <<run, due>>

\* _run_tasks -> start_next_run -> _resume_next_run: RunStore.resume_run, then
\* TaskStore.get_task. A deleted task's run fails ("The task was deleted").
\* Otherwise _run_tasks tracks it.
WorkerResumesRun(t) ==
    /\ worker = "up" /\ pc = "idle" /\ HasSlot
    /\ run[t] = "interrupted"
    /\ IF exists[t]
         THEN /\ run' = [run EXCEPT ![t] = "running"]
              /\ owned' = owned \cup {t}
              /\ UNCHANGED due
         ELSE /\ Finish(t, "failed")
              /\ UNCHANGED owned
    /\ UNCHANGED <<exists, queued, disabled, interruptions, starts,
                   requested, worker, ctxCancelled, pc, pcTask, limit>>

\* start_next_run -> _start_run -> TaskStore.mark_started: one transaction that
\* clears queued and reschedules. _resume_next_run found no interrupted run.
WorkerMarksStarted(t) ==
    /\ worker = "up" /\ pc = "idle" /\ HasSlot
    /\ \A u \in Tasks : run[u] # "interrupted"
    /\ exists[t] /\ ~disabled[t]
    /\ queued[t] \/ (due[t] /\ Status(t) \notin Unfinished)   \* list_startable_tasks
    /\ starts[t] < MaxStarts
    /\ queued' = [queued EXCEPT ![t] = FALSE]
    /\ due' = [due EXCEPT ![t] = FALSE]
    /\ pcTask' = t
    /\ IF "fix_atomic_start" \in Switches
         \* Variant: mark_started and create_run in one transaction
         THEN /\ run[t] \notin Unfinished
              /\ run' = [run EXCEPT ![t] = "running"]
              /\ interruptions' = [interruptions EXCEPT ![t] = 0]
              /\ starts' = [starts EXCEPT ![t] = @ + 1]
              /\ requested' = [requested EXCEPT ![t] = FALSE]
              /\ pc' = "created"
         ELSE /\ pc' = "marked"
              /\ UNCHANGED <<run, interruptions, starts, requested>>
    /\ UNCHANGED <<exists, disabled, worker, owned, ctxCancelled, limit>>

\* _start_run -> RunStore.create_run. runs has no foreign key, so it also
\* succeeds for a task the API deleted since mark_started.
\* _run_tasks finishes a start_next_run it began even after a signal.
WorkerCreatesRun ==
    /\ pc = "marked" /\ worker \in {"up", "stopping"}
    /\ LET t == pcTask IN
       IF run[t] \in Unfinished
         \* runs_unfinished rejects it, and start_next_run returns the error
         THEN /\ pc' = "idle"
              /\ UNCHANGED <<run, interruptions, starts, requested>>
         ELSE /\ run' = [run EXCEPT ![t] = "running"]
              /\ interruptions' = [interruptions EXCEPT ![t] = 0]
              /\ starts' = [starts EXCEPT ![t] = @ + 1]
              /\ requested' = [requested EXCEPT ![t] = FALSE]
              /\ pc' = "created"
    /\ UNCHANGED <<exists, queued, disabled, due, worker, owned, ctxCancelled,
                   pcTask, limit>>

\* _start_run -> TaskStore.get_task: a deleted task's run is deleted
\* (RunStore.delete_run). Otherwise _run_tasks tracks it and starts _do_run.
WorkerChecksTask ==
    /\ pc = "created" /\ worker \in {"up", "stopping"}
    /\ LET t == pcTask IN
       IF exists[t]
         THEN /\ owned' = owned \cup {t}
              /\ UNCHANGED run
         ELSE /\ run' = [run EXCEPT ![t] = "none"]
              /\ UNCHANGED owned
    /\ pc' = "idle"
    /\ UNCHANGED <<exists, queued, disabled, due, interruptions, starts,
                   requested, worker, ctxCancelled, pcTask, limit>>

\* _do_run ends: the agent returned, failed or timed out
RunEnds(t) ==
    /\ t \in owned /\ t \notin ctxCancelled
    /\ \E status \in {"success", "failed"} : Finish(t, status)
    /\ owned' = owned \ {t}
    /\ UNCHANGED <<exists, queued, disabled, interruptions, starts, requested,
                   worker, ctxCancelled, pc, pcTask, limit>>

\* _do_run's is_stopping sees RunStore.is_cancelling
RunSeesCancel(t) ==
    /\ t \in owned /\ run[t] = "cancelling"
    /\ Finish(t, "cancelled")
    /\ owned' = owned \ {t}
    /\ ctxCancelled' = ctxCancelled \ {t}
    /\ UNCHANGED <<exists, queued, disabled, interruptions, starts, requested,
                   worker, pc, pcTask, limit>>

\* _do_run never reaches finish_run once _terminate() killed the process
RunAbandoned(t) ==
    /\ t \in owned /\ t \in ctxCancelled
    /\ owned' = owned \ {t}
    /\ ctxCancelled' = ctxCancelled \ {t}
    /\ UNCHANGED <<exists, queued, disabled, due, run, interruptions, starts,
                   requested, worker, pc, pcTask, limit>>

\* SIGTERM: _terminate() interrupts the tracked runs (TaskService.interrupt_run)
\* and cancels their contexts
WorkerTerminated ==
    /\ worker = "up"
    /\ run' = [t \in Tasks |->
                IF t \in owned /\ run[t] = "running" THEN "interrupted" ELSE run[t]]
    /\ interruptions' = [t \in Tasks |->
                IF t \in owned /\ run[t] = "running"
                THEN interruptions[t] + 1 ELSE interruptions[t]]
    /\ ctxCancelled' = owned
    /\ worker' = "stopping"
    /\ UNCHANGED <<exists, queued, disabled, due, starts, requested, owned,
                   pc, pcTask, limit>>

\* SIGINT or stop(): the runs in progress finish
WorkerStopped ==
    /\ worker = "up"
    /\ worker' = "stopping"
    /\ UNCHANGED <<exists, queued, disabled, due, run, interruptions, starts,
                   requested, owned, ctxCancelled, pc, pcTask, limit>>

\* _run_tasks returns once the runs in progress have
WorkerExits ==
    /\ worker = "stopping" /\ owned = {} /\ pc = "idle"
    /\ worker' = "down"
    /\ UNCHANGED <<exists, queued, disabled, due, run, interruptions, starts,
                   requested, owned, ctxCancelled, pc, pcTask, limit>>

\* SIGKILL, a crash or power loss, between any two statements
WorkerKilled ==
    /\ worker \in {"up", "stopping"}
    /\ worker' = "down"
    /\ owned' = {}
    /\ ctxCancelled' = {}
    /\ pc' = "idle"
    /\ UNCHANGED <<exists, queued, disabled, due, run, interruptions, starts,
                   requested, pcTask, limit>>

\* Worker.start -> _recover_runs -> TaskService.recover_runs: cancelling runs
\* end, running ones are interrupted, then any interrupted at least
\* MaxInterruptions times fail; 0 disables the limit. Modeled as one step.
WorkerStarts ==
    /\ worker = "down"
    /\ LET keep == "recover_keeps_running" \in Switches
           r1 == [t \in Tasks |->
                    CASE run[t] = "cancelling" -> "cancelled"
                      [] run[t] = "running" /\ ~keep -> "interrupted"
                      [] OTHER -> run[t]]
           i1 == [t \in Tasks |->
                    IF run[t] = "running" /\ ~keep
                    THEN interruptions[t] + 1 ELSE interruptions[t]]
           r2 == [t \in Tasks |->
                    IF MaxInterruptions > 0 /\ r1[t] \in Unfinished
                       /\ i1[t] >= MaxInterruptions
                    THEN "failed" ELSE r1[t]]
       IN /\ run' = r2
          /\ interruptions' = i1
          /\ due' = [t \in Tasks |->
                       IF run[t] \in Unfinished /\ r2[t] \notin Unfinished
                       THEN FALSE ELSE due[t]]
    /\ worker' = "up"
    /\ UNCHANGED <<exists, queued, disabled, starts, requested, owned,
                   ctxCancelled, pc, pcTask, limit>>

(* ------------------------------ API ----------------------------------- *)

\* TaskStore.cancel_task: unqueue a pending task, or mark its unfinished run
\* cancelling for the worker to end
UserCancels(t) ==
    /\ exists[t]
    /\ \/ /\ queued[t]
          /\ queued' = [queued EXCEPT ![t] = FALSE]
          /\ requested' = [requested EXCEPT ![t] = FALSE]
          /\ UNCHANGED <<run, due>>
       \/ /\ ~queued[t] /\ run[t] \in Unfinished
          /\ IF "fix_cancel_ends_waiting" \in Switches /\ run[t] = "interrupted"
               \* Variant: no worker is doing it, so it ends at once
               THEN Finish(t, "cancelled")
               ELSE /\ run' = [run EXCEPT ![t] = "cancelling"]
                    /\ UNCHANGED due
          /\ UNCHANGED <<queued, requested>>
    /\ UNCHANGED <<exists, disabled, interruptions, starts, worker, owned,
                   ctxCancelled, pc, pcTask, limit>>

\* TaskStore.retry_task
UserRetries(t) ==
    /\ exists[t] /\ ~disabled[t]
    /\ Status(t) \notin {"pending"} \cup Unfinished
    /\ starts[t] < MaxStarts
    /\ queued' = [queued EXCEPT ![t] = TRUE]
    /\ requested' = [requested EXCEPT ![t] = TRUE]
    /\ UNCHANGED <<exists, disabled, due, run, interruptions, starts, worker,
                   owned, ctxCancelled, pc, pcTask, limit>>

\* TaskStore.delete_task: refused while its latest run is unfinished
UserDeletes(t) ==
    /\ exists[t]
    /\ Status(t) \notin Unfinished \/ "delete_ignores_runs" \in Switches
    /\ exists' = [exists EXCEPT ![t] = FALSE]
    /\ run' = [run EXCEPT ![t] = "none"]
    /\ queued' = [queued EXCEPT ![t] = FALSE]
    /\ requested' = [requested EXCEPT ![t] = FALSE]
    /\ due' = [due EXCEPT ![t] = FALSE]
    /\ UNCHANGED <<disabled, interruptions, starts, worker, owned, ctxCancelled,
                   pc, pcTask, limit>>

\* TaskStore.set_disabled: disabling also unqueues, and both reschedule
UserTogglesDisabled(t) ==
    /\ t \in Scheduled /\ exists[t]
    /\ disabled' = [disabled EXCEPT ![t] = ~@]
    /\ queued' = [queued EXCEPT ![t] = @ /\ disabled[t]]
    /\ requested' = [requested EXCEPT ![t] = @ /\ disabled[t]]
    /\ due' = [due EXCEPT ![t] = FALSE]
    /\ UNCHANGED <<exists, run, interruptions, starts, worker, owned,
                   ctxCancelled, pc, pcTask, limit>>

\* Time reaches next_run_at
TimePasses(t) ==
    /\ t \in Scheduled /\ exists[t] /\ ~disabled[t] /\ ~due[t]
    /\ due' = [due EXCEPT ![t] = TRUE]
    /\ UNCHANGED <<exists, queued, disabled, run, interruptions, starts,
                   requested, worker, owned, ctxCancelled, pc, pcTask, limit>>

\* Settings -> General -> Tasks at once, which MaxConcurrentRuns rereads
UserSetsLimit ==
    /\ \E n \in Limits \ {limit} : limit' = n
    /\ UNCHANGED <<exists, queued, disabled, due, run, interruptions, starts,
                   requested, worker, owned, ctxCancelled, pc, pcTask>>

Next ==
    \/ \E t \in Tasks :
          \/ WorkerResumesRun(t) \/ WorkerMarksStarted(t)
          \/ RunEnds(t) \/ RunSeesCancel(t) \/ RunAbandoned(t)
          \/ UserCancels(t) \/ UserRetries(t) \/ UserDeletes(t)
          \/ UserTogglesDisabled(t) \/ TimePasses(t)
    \/ WorkerCreatesRun \/ WorkerChecksTask
    \/ WorkerTerminated \/ WorkerStopped \/ WorkerExits \/ WorkerKilled
    \/ WorkerStarts
    \/ UserSetsLimit

Spec == Init /\ [][Next]_vars

(* ---------------------------- Properties ------------------------------ *)

\* The worker never does work for a deleted task
OwnedTasksExist == \A t \in owned : exists[t]

\* A pending run (a new one-time task, or Retry) starts, unless the user
\* cancels, disables or deletes it: it's queued, or being started
RequestNotLost ==
    \A t \in Tasks :
        requested[t] => (queued[t] \/ (pc = "marked" /\ pcTask = t))

\* While the worker is up, it's doing every running or cancelling run, so
\* each one ends. Nothing else ends them until the worker starts again.
UnfinishedRunsHaveAnOwner ==
    worker = "up" =>
        \A t \in Tasks :
            run[t] \in {"running", "cancelling"} =>
                (t \in owned \/ (pc = "created" /\ pcTask = t))

=============================================================================
