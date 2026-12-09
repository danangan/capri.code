----------------------------- MODULE VmCleanup -----------------------------
\* Who still has to delete each Lima VM? Paths are in backend/src/loom_code.
\* A step here is one DB transaction, limactl command, or change to a process.
EXTENDS FiniteSets

CONSTANTS
    Runs, Chats,
    Workers,      \* Worker processes, which do runs
    Apis,         \* API processes, which reply in chats
    LateCommand,  \* `limactl clone` can outlive a process that dies on its own
    ApiCrash,     \* An API can die without stopping, such as when it runs out of memory
    Variant       \* "code", or a change to it (see check.py)

Jobs == Runs \cup Chats \* A run's VM is named after the run, and a chat's after the chat
Hosts == Workers \cup Apis
None == "none"

VARIABLES
    status, \* Runs: in the DB. "ended" is success, failed or cancelled. Chats: "saved" or "deleted".
    agent,  \* Jobs: what the agent and its AgentContext are doing
    clone,  \* Jobs: whether `limactl clone` is running
    vm,     \* Jobs: whether the VM exists, even partly
    pc,     \* Hosts: the next step
    todo,   \* Workers: the runs found at startup that still need discard_sandbox
    job,    \* Workers: the run its thread is doing
    holder  \* Chats: the API whose ChatService has the chat's agent, replying or cached

vars == <<status, agent, clone, vm, pc, todo, job, holder>>

Unfinished == {"running", "cancelling", "interrupted"} \* core/tasks/dto.py UNFINISHED
Busy == {"working", "creating", "using"}
Startup == {"list", "discard", "recover"}

TypeOK ==
    /\ status \in [Jobs -> {"pending", "running", "cancelling", "interrupted", "ended",
                            "deleted", "saved"}]
    /\ agent \in [Jobs -> Busy \cup {None, "cached", "stopped", "exited", "crashed"}]
    /\ clone \in [Jobs -> BOOLEAN]
    /\ vm \in [Jobs -> BOOLEAN]
    /\ pc \in [Hosts -> {"off", "waiting", "idle"} \cup Startup]
    /\ todo \in [Hosts -> SUBSET Runs]
    /\ job \in [Hosts -> Runs \cup {None}]
    /\ holder \in [Chats -> Apis \cup {None}]

\* If a run's VM exists, the run is unfinished in the DB, so the next worker will find it,
\* or a worker has it on its list. If a chat's VM exists, a running API has the chat's
\* agent, which deletes it when it's retired. Otherwise, nothing will delete the VM.
NoForgottenVM ==
    /\ \A r \in Runs : vm[r] => (status[r] \in Unfinished \/ \E w \in Workers : r \in todo[w])
    /\ \A c \in Chats : vm[c] => holder[c] # None

Init ==
    /\ status = [j \in Jobs |-> IF j \in Runs THEN "pending" ELSE "saved"]
    /\ agent = [j \in Jobs |-> None]
    /\ clone = [j \in Jobs |-> FALSE]
    /\ vm = [j \in Jobs |-> FALSE]
    /\ pc = [h \in Hosts |-> "off"]
    /\ todo = [h \in Hosts |-> {}]
    /\ job = [h \in Hosts |-> None]
    /\ holder = [c \in Chats |-> None]

HasLock(w) == pc[w] \in Startup \cup {"idle"}
UnfinishedRuns == {r \in Runs : status[r] \in Unfinished}
Free(r) == [h \in Hosts |-> IF job[h] = r THEN None ELSE job[h]]
Held(a) == {c \in Chats : holder[c] = a}

\* A killed clone can leave part of a VM
KillClones(jobs) ==
    /\ clone' = [j \in Jobs |-> IF j \in jobs THEN FALSE ELSE clone[j]]
    /\ vm' \in {v \in [Jobs -> BOOLEAN] :
                  \A j \in Jobs : IF j \in jobs /\ clone[j] THEN (vm[j] => v[j]) ELSE v[j] = vm[j]}

------------------------------------------------------------------------------
\* Worker startup. core/worker/worker.py: run, Worker.start, Worker._recover_runs.

StartHost(h) ==
    /\ pc[h] = "off"
    /\ pc' = [pc EXCEPT ![h] = IF h \in Apis THEN "idle" ELSE "waiting"]
    /\ UNCHANGED <<status, agent, clone, vm, todo, job, holder>>

\* core/worker/process_lock.py: process_lock. One worker at a time. APIs have no lock.
TakeLock(w) ==
    /\ pc[w] = "waiting"
    /\ \/ \A other \in Workers : ~HasLock(other)
       \/ Variant = "no_lock"
    /\ pc' = [pc EXCEPT ![w] = IF Variant = "recover_before_discard" THEN "recover" ELSE "list"]
    /\ UNCHANGED <<status, agent, clone, vm, todo, job, holder>>

\* TaskService.list_unfinished_runs: running, cancelling and interrupted runs
List(w) ==
    /\ pc[w] = "list"
    /\ todo' = [todo EXCEPT ![w] =
                  IF Variant = "list_running_only"
                    THEN {r \in Runs : status[r] \in {"running", "cancelling"}}
                    ELSE UnfinishedRuns]
    /\ pc' = [pc EXCEPT ![w] = "discard"]
    /\ UNCHANGED <<status, agent, clone, vm, job, holder>>

\* discard_sandbox -> LimaSandboxProvider.discard -> `limactl delete --force`
DiscardInterrupted(w, r) ==
    /\ pc[w] = "discard"
    /\ r \in todo[w]
    /\ vm' = IF Variant = "no_startup_discard" THEN vm ELSE [vm EXCEPT ![r] = FALSE]
    /\ todo' = [todo EXCEPT ![w] = @ \ {r}]
    /\ UNCHANGED <<status, agent, clone, pc, job, holder>>

FinishDiscarding(w) ==
    /\ pc[w] = "discard"
    /\ todo[w] = {}
    /\ pc' = [pc EXCEPT ![w] = IF Variant = "recover_before_discard" THEN "idle" ELSE "recover"]
    /\ UNCHANGED <<status, agent, clone, vm, todo, job, holder>>

\* TaskService.recover_runs, one transaction per run: cancelling ones end, running ones
\* become interrupted, and interrupted ones past MAX_INTERRUPTIONS fail. Which ones are
\* past it isn't modeled, so any interrupted one may end.
RecoverRun(w, r) ==
    /\ pc[w] = "recover"
    /\ status[r] \in Unfinished
    /\ status' = [status EXCEPT ![r] =
                    CASE @ = "cancelling" -> "ended"
                      [] @ = "running" -> "interrupted"
                      [] OTHER -> "ended"]
    /\ IF Variant = "recover_before_discard"
         THEN todo' = [todo EXCEPT ![w] = @ \cup {r}]
         ELSE UNCHANGED todo
    /\ UNCHANGED <<agent, clone, vm, pc, job, holder>>

FinishRecovering(w) ==
    /\ pc[w] = "recover"
    /\ pc' = [pc EXCEPT ![w] = IF Variant = "recover_before_discard" THEN "discard" ELSE "idle"]
    /\ UNCHANGED <<status, agent, clone, vm, todo, job, holder>>

------------------------------------------------------------------------------
\* The worker's thread, one run at a time

\* Worker._run_tasks, TaskService.start_next_run: continues an interrupted run, under
\* the same ID, or starts a new one. do_run calls the agent.
StartRun(w, r) ==
    /\ w \in Workers
    /\ pc[w] = "idle"
    /\ job[w] = None
    /\ status[r] \in {"pending", "interrupted"}
    /\ status' = [status EXCEPT ![r] = "running"]
    /\ agent' = [agent EXCEPT ![r] = "working"]
    /\ job' = [job EXCEPT ![w] = r]
    /\ UNCHANGED <<clone, vm, pc, todo, holder>>

\* Worker._terminate, on SIGTERM: TaskService.interrupt_run, then StopHost
InterruptRun(w) ==
    /\ w \in Workers
    /\ job[w] # None
    /\ status[job[w]] = "running"
    /\ status' = [status EXCEPT ![job[w]] = "interrupted"]
    /\ UNCHANGED <<agent, clone, vm, pc, todo, job, holder>>

------------------------------------------------------------------------------
\* Chat replies. core/chats/service.py: ChatService. A reply runs in its POST request.
\* The chat's agent, and its sandbox, are kept for AGENT_TTL_SECONDS after it.

\* ChatService._stream and _get_agent: the cached agent, or a new one. An API replies in
\* several chats at once, and one chat has one reply at a time (_busy).
StartReply(a, c) ==
    /\ a \in Apis
    /\ pc[a] = "idle"
    /\ status[c] = "saved"
    /\ \/ agent[c] = "cached" /\ holder[c] = a
       \/ agent[c] \in {None, "exited", "crashed"} /\ holder[c] = None
    /\ agent' = [agent EXCEPT ![c] = IF @ = "cached" THEN "using" ELSE "working"]
    /\ holder' = [holder EXCEPT ![c] = a]
    /\ UNCHANGED <<status, clone, vm, pc, todo, job>>

\* A successful reply keeps the agent, and its sandbox
CacheAgent(c) ==
    /\ c \in Chats
    /\ agent[c] \in {"working", "using"}
    /\ agent' = [agent EXCEPT ![c] = "cached"]
    /\ UNCHANGED <<status, clone, vm, pc, todo, job, holder>>

\* ChatService._retire: a failed or stopped reply (_fail), an agent past its TTL
\* (_sweep, _get_agent) or of a deleted chat (delete_chat), or every agent when the
\* API stops (close). ChatAgent.close -> AgentContext.close, see StopSandbox.
Retire(c) ==
    /\ c \in Chats
    /\ agent[c] \in {"working", "using", "cached"}
    /\ \/ vm' = [vm EXCEPT ![c] = FALSE]
       \/ Variant = "no_delete_if_stop_fails" /\ UNCHANGED vm
    /\ agent' = [agent EXCEPT ![c] = "exited"]
    /\ holder' = [holder EXCEPT ![c] = None]
    /\ UNCHANGED <<status, clone, pc, todo, job>>

------------------------------------------------------------------------------
\* core/agent: ensure_sandbox and AgentContext.close share context.sandbox_lock, so a
\* sandbox isn't stopped while it's being created, and context.closed stops a later tool
\* call from creating one.

StartClone(j) ==
    /\ \/ agent[j] = "working"
       \* A tool call still running after the agent stopped
       \/ Variant = "create_after_close" /\ agent[j] \in {"stopped", "exited"} /\ ~clone[j] /\ ~vm[j]
    /\ agent' = [agent EXCEPT ![j] = IF @ = "working" THEN "creating" ELSE @]
    /\ clone' = [clone EXCEPT ![j] = TRUE]
    /\ UNCHANGED <<status, vm, pc, todo, job, holder>>

\* The agent may already have died (see LateCommand). A clone onto a VM that's left
\* fails, and the VM stays.
FinishClone(j) ==
    /\ clone[j]
    /\ clone' = [clone EXCEPT ![j] = FALSE]
    /\ vm' = [vm EXCEPT ![j] = TRUE]
    /\ agent' = [agent EXCEPT ![j] = IF @ = "creating" THEN "using" ELSE @]
    /\ UNCHANGED <<status, pc, todo, job, holder>>

\* The end of agent_context, for a run: AgentContext.close -> LimaSandboxProvider.stop,
\* if there's a sandbox. It runs `limactl delete --force` even if `limactl stop` fails,
\* and close ignores the error. The agent gets here at its next step when the run is
\* cancelled or times out.
StopSandbox(r) ==
    /\ r \in Runs
    /\ agent[r] \in {"working", "using"} \cup
         (IF Variant = "stop_while_creating" THEN {"creating"} ELSE {})
    /\ IF Variant = "save_before_stop"
         THEN /\ status' = IF status[r] \in Unfinished
                             THEN [status EXCEPT ![r] = "ended"] ELSE status
              /\ UNCHANGED vm
         ELSE /\ \/ vm' = [vm EXCEPT ![r] = FALSE]
                 \/ Variant = "no_delete_if_stop_fails" /\ UNCHANGED vm
              /\ UNCHANGED status
    /\ agent' = [agent EXCEPT ![r] = "stopped"]
    /\ UNCHANGED <<clone, pc, todo, job, holder>>

\* TaskService.finish_run, which skips ended runs
SaveResult(r) ==
    /\ r \in Runs
    /\ agent[r] = "stopped"
    /\ IF Variant = "save_before_stop"
         THEN vm' = [vm EXCEPT ![r] = FALSE] /\ UNCHANGED status
         ELSE /\ status' = IF status[r] \in Unfinished
                             THEN [status EXCEPT ![r] = "ended"] ELSE status
              /\ UNCHANGED vm
    /\ agent' = [agent EXCEPT ![r] = "exited"]
    /\ job' = Free(r)
    /\ UNCHANGED <<clone, pc, todo, holder>>

------------------------------------------------------------------------------
\* A worker or API stops at once. On SIGTERM, worker.py: Worker._terminate kills the
\* worker with its commands, including a clone. A process that dies on its own, such as
\* when it runs out of memory, leaves its clone running (see LateCommand). The OS
\* releases a worker's lock. Ctrl-C lets a worker's run finish, which other steps cover.
StopHost(h) ==
    /\ pc[h] # "off"
    /\ h \in Apis => ApiCrash
    /\ LET lost == IF h \in Workers
                     THEN (IF job[h] # None /\ agent[job[h]] \in Busy \cup {"stopped"}
                             THEN {job[h]} ELSE {})
                     ELSE {c \in Held(h) : agent[c] \in Busy \cup {"cached"}} IN
         /\ agent' = [j \in Jobs |-> IF j \in lost THEN "crashed" ELSE agent[j]]
         /\ IF LateCommand \/ (Variant = "kill_worker_only" /\ h \in Workers)
              THEN UNCHANGED <<clone, vm>> ELSE KillClones(lost)
    /\ pc' = [pc EXCEPT ![h] = "off"]
    /\ todo' = [todo EXCEPT ![h] = {}]
    /\ job' = [job EXCEPT ![h] = None]
    /\ holder' = [c \in Chats |-> IF holder[c] = h THEN None ELSE holder[c]]
    /\ UNCHANGED status

\* An API stops on SIGTERM, as the app stops it: ChatService.interrupt, then uvicorn
\* waits for the streams, then ChatService.close retires every agent. Retiring one waits
\* for a clone it's making (sandbox_lock).
ShutDownApi(a) ==
    /\ a \in Apis
    /\ pc[a] # "off"
    /\ \A c \in Held(a) : agent[c] # "creating"
    /\ IF Variant = "no_close_on_shutdown"
         THEN UNCHANGED vm
         ELSE \/ vm' = [c \in Jobs |-> IF c \in Held(a) THEN FALSE ELSE vm[c]]
              \/ Variant = "no_delete_if_stop_fails" /\ UNCHANGED vm
    /\ agent' = [j \in Jobs |-> IF j \in Held(a) THEN "exited" ELSE agent[j]]
    /\ holder' = [c \in Chats |-> IF holder[c] = a THEN None ELSE holder[c]]
    /\ pc' = [pc EXCEPT ![a] = "off"]
    /\ UNCHANGED <<status, clone, todo, job>>

------------------------------------------------------------------------------
\* The user, through the API: core/tasks/task_store.py. A retry is like another run.

\* TaskStore.cancel_task. A running run's agent stops at its next step, which is
\* StopSandbox, then SaveResult. A cancelled interrupted run ends when a worker starts.
Cancel(r) ==
    /\ r \in Runs
    /\ status[r] \in {"pending", "running", "interrupted"}
    /\ status' = [status EXCEPT ![r] = IF @ = "pending" THEN "ended" ELSE "cancelling"]
    /\ UNCHANGED <<agent, clone, vm, pc, todo, job, holder>>

\* TaskStore.delete_task, which keeps tasks with an unfinished run
DeleteRun(r) ==
    /\ r \in Runs
    /\ status[r] \in {"pending", "ended"} \cup (IF Variant = "delete_running" THEN {"running"} ELSE {})
    /\ status' = [status EXCEPT ![r] = "deleted"]
    /\ UNCHANGED <<agent, clone, vm, pc, todo, job, holder>>

\* ChatService.delete_chat, which refuses during a reply, retires the chat's agent in
\* that API, then deletes the chat
DeleteChat(c) ==
    /\ c \in Chats
    /\ status[c] = "saved"
    /\ agent[c] \notin Busy
    /\ IF agent[c] = "cached"
         THEN /\ vm' = [vm EXCEPT ![c] = FALSE]
              /\ agent' = [agent EXCEPT ![c] = "exited"]
              /\ holder' = [holder EXCEPT ![c] = None]
         ELSE UNCHANGED <<vm, agent, holder>>
    /\ status' = [status EXCEPT ![c] = "deleted"]
    /\ UNCHANGED <<clone, pc, todo, job>>

\* core/sandbox/cleanup.py: Sandbox.delete, which the user can run at any time, without a
\* lock. It doesn't write to the DB. Its checks were made earlier, and only make it delete
\* less, so they're left out.
CleanUpSandbox(j) ==
    /\ vm[j]
    /\ vm' = [vm EXCEPT ![j] = FALSE]
    /\ UNCHANGED <<status, agent, clone, pc, todo, job, holder>>

Next ==
    \/ \E h \in Hosts : StartHost(h)
    \/ \E w \in Workers : TakeLock(w)
    \/ \E w \in Workers : List(w)
    \/ \E w \in Workers, r \in Runs : DiscardInterrupted(w, r)
    \/ \E w \in Workers : FinishDiscarding(w)
    \/ \E w \in Workers, r \in Runs : RecoverRun(w, r)
    \/ \E w \in Workers : FinishRecovering(w)
    \/ \E w \in Workers, r \in Runs : StartRun(w, r)
    \/ \E w \in Workers : InterruptRun(w)
    \/ \E a \in Apis, c \in Chats : StartReply(a, c)
    \/ \E c \in Chats : CacheAgent(c)
    \/ \E c \in Chats : Retire(c)
    \/ \E j \in Jobs : StartClone(j)
    \/ \E j \in Jobs : FinishClone(j)
    \/ \E r \in Runs : StopSandbox(r)
    \/ \E r \in Runs : SaveResult(r)
    \/ \E h \in Hosts : StopHost(h)
    \/ \E a \in Apis : ShutDownApi(a)
    \/ \E r \in Runs : Cancel(r)
    \/ \E r \in Runs : DeleteRun(r)
    \/ \E c \in Chats : DeleteChat(c)
    \/ \E j \in Jobs : CleanUpSandbox(j)

Spec == Init /\ [][Next]_vars
=============================================================================
