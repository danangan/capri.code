----------------------------- MODULE VmCleanup -----------------------------
\* Who still has to delete each Lima VM? Paths are in backend/src/loom_code.
\* A step here is one DB transaction, limactl command, or change to a process.
EXTENDS FiniteSets

CONSTANTS
    Runs, Replies,
    Workers,      \* Worker processes, which do runs
    Apis,         \* API processes, which do replies
    LateCommand,  \* `limactl clone` can outlive a process that dies on its own
    Variant       \* "code", or a change to it (see check.py)

Jobs == Runs \cup Replies \* A run's VM is named after the run, and a reply's after its chat
Hosts == Workers \cup Apis
None == "none"

VARIABLES
    status, \* Jobs: in the DB. "ended" is success, failed or cancelled.
    agent,  \* Jobs: what Agent._context is doing, in its host's thread
    clone,  \* Jobs: whether `limactl clone` is running
    vm,     \* Jobs: whether the VM exists, even partly
    pc,     \* Hosts: the next step
    todo,   \* Hosts: the runs or replies found at startup that still need discard_sandbox
    job     \* Hosts: the run or reply its thread is doing

vars == <<status, agent, clone, vm, pc, todo, job>>

Unfinished == {"running", "cancelling"} \* core/tasks/run_store.py UNFINISHED
Alive == {"working", "creating", "using", "stopped"}
Startup == {"list", "discard", "end"}

TypeOK ==
    /\ status \in [Jobs -> {"pending", "running", "cancelling", "ended", "deleted"}]
    /\ agent \in [Jobs -> Alive \cup {None, "exited", "crashed"}]
    /\ clone \in [Jobs -> BOOLEAN]
    /\ vm \in [Jobs -> BOOLEAN]
    /\ pc \in [Hosts -> {"off", "waiting", "idle"} \cup Startup]
    /\ todo \in [Hosts -> SUBSET Jobs]
    /\ job \in [Hosts -> Jobs \cup {None}]

\* If a VM exists, its run or reply is unfinished in the DB, so the next worker or API
\* will find it, or one has it on its list. Otherwise, nothing will delete the VM.
NoForgottenVM ==
    \A j \in Jobs : vm[j] => (status[j] \in Unfinished \/ \E h \in Hosts : j \in todo[h])

Init ==
    /\ status = [j \in Jobs |-> "pending"]
    /\ agent = [j \in Jobs |-> None]
    /\ clone = [j \in Jobs |-> FALSE]
    /\ vm = [j \in Jobs |-> FALSE]
    /\ pc = [h \in Hosts |-> "off"]
    /\ todo = [h \in Hosts |-> {}]
    /\ job = [h \in Hosts |-> None]

Kind(h) == IF h \in Workers THEN Runs ELSE Replies
Peers(h) == IF h \in Workers THEN Workers ELSE Apis
HasLock(h) == pc[h] \in Startup \cup {"idle"}
UnfinishedIn(jobs) == {j \in jobs : status[j] \in Unfinished}
End(jobs) == [j \in Jobs |-> IF j \in jobs THEN "ended" ELSE status[j]]
Free(j) == [h \in Hosts |-> IF job[h] = j THEN None ELSE job[h]]

\* A killed clone can leave part of a VM
KillClones(jobs) ==
    /\ clone' = [j \in Jobs |-> IF j \in jobs THEN FALSE ELSE clone[j]]
    /\ vm' \in {v \in [Jobs -> BOOLEAN] :
                  \A j \in Jobs : IF j \in jobs /\ clone[j] THEN (vm[j] => v[j]) ELSE v[j] = vm[j]}

------------------------------------------------------------------------------
\* Startup. worker.py: worker, and core/worker/worker.py: run_worker. core/api/app.py:
\* create_app, and core/chats/replies.py: ChatService.start, which blocks the API's startup.

StartHost(h) ==
    /\ pc[h] = "off"
    /\ pc' = [pc EXCEPT ![h] = "waiting"]
    /\ UNCHANGED <<status, agent, clone, vm, todo, job>>

\* core/process_lock.py: process_lock. One worker, and one API, at a time.
TakeLock(h) ==
    /\ pc[h] = "waiting"
    /\ \/ \A other \in Peers(h) : ~HasLock(other)
       \/ Variant = "no_lock" /\ h \in Workers
       \/ Variant = "no_reply_lock" /\ h \in Apis
    /\ pc' = [pc EXCEPT ![h] = IF Variant = "end_before_startup_discard" THEN "end" ELSE "list"]
    /\ UNCHANGED <<status, agent, clone, vm, todo, job>>

\* RunStore.list_unfinished_runs, or ChatStore.list_chats_with_running_reply, which
\* includes cancelling replies
List(h) ==
    /\ pc[h] = "list"
    /\ todo' = [todo EXCEPT ![h] =
                  IF h \in Apis /\ Variant = "replies_list_running_only"
                    THEN {c \in Replies : status[c] = "running"} ELSE UnfinishedIn(Kind(h))]
    /\ pc' = [pc EXCEPT ![h] = "discard"]
    /\ UNCHANGED <<status, agent, clone, vm, job>>

\* discard_sandbox -> LimaSandboxProvider.discard -> `limactl delete --force`
DiscardInterrupted(h, j) ==
    /\ pc[h] = "discard"
    /\ j \in todo[h]
    /\ vm' = IF Variant = "no_startup_discard" THEN vm ELSE [vm EXCEPT ![j] = FALSE]
    /\ todo' = [todo EXCEPT ![h] = @ \ {j}]
    /\ UNCHANGED <<status, agent, clone, pc, job>>

FinishDiscarding(h) ==
    /\ pc[h] = "discard"
    /\ todo[h] = {}
    /\ pc' = [pc EXCEPT ![h] = IF Variant = "end_before_startup_discard" THEN "idle" ELSE "end"]
    /\ UNCHANGED <<status, agent, clone, vm, todo, job>>

\* RunStore.end_interrupted_runs, or ChatStore.fail_running_replies
EndInterrupted(h) ==
    /\ pc[h] = "end"
    /\ status' = End(UnfinishedIn(Kind(h)))
    /\ IF Variant = "end_before_startup_discard"
         THEN /\ todo' = [todo EXCEPT ![h] = UnfinishedIn(Kind(h))]
              /\ pc' = [pc EXCEPT ![h] = "discard"]
         ELSE /\ pc' = [pc EXCEPT ![h] = "idle"]
              /\ UNCHANGED todo
    /\ UNCHANGED <<agent, clone, vm, job>>

------------------------------------------------------------------------------
\* The thread that does the work, one run or reply at a time

\* core/worker/worker.py: run_tasks, RunStore.start_next_run. do_run calls the agent.
StartNextRun(w, r) ==
    /\ w \in Workers
    /\ pc[w] = "idle"
    /\ job[w] = None
    /\ status[r] = "pending"
    /\ status' = [status EXCEPT ![r] = "running"]
    /\ agent' = [agent EXCEPT ![r] = "working"]
    /\ job' = [job EXCEPT ![w] = r]
    /\ UNCHANGED <<clone, vm, pc, todo>>

\* core/chats/replies.py: ChatService.reply, which POST /chats and /chats/{id}/messages call,
\* and ChatService.start for pending replies. In the reply's thread, ChatService._run:
\* ChatStore.claim_reply. ChatService._reply creates an agent and calls it.
\* An API replies to several chats at once, which one reply here can't show.
ClaimReply(a, c) ==
    /\ a \in Apis
    /\ pc[a] = "idle"
    /\ job[a] = None
    /\ status[c] = "pending"
    /\ status' = [status EXCEPT ![c] = "running"]
    /\ agent' = [agent EXCEPT ![c] = "working"]
    /\ job' = [job EXCEPT ![a] = c]
    /\ UNCHANGED <<clone, vm, pc, todo>>

------------------------------------------------------------------------------
\* core/agent: ensure_sandbox and BaseAgent._context. ensure_sandbox and the end of
\* BaseAgent._context share context.sandbox_lock, so a sandbox isn't stopped while it's
\* being created, and context.closed stops a later tool call from creating one.

StartClone(j) ==
    /\ \/ agent[j] = "working"
       \* A tool call still running after the agent stopped
       \/ Variant = "create_after_close" /\ agent[j] = "stopped" /\ ~clone[j] /\ ~vm[j]
    /\ agent' = [agent EXCEPT ![j] = IF @ = "working" THEN "creating" ELSE @]
    /\ clone' = [clone EXCEPT ![j] = TRUE]
    /\ UNCHANGED <<status, vm, pc, todo, job>>

\* The agent may already have died (see LateCommand)
FinishClone(j) ==
    /\ clone[j]
    /\ clone' = [clone EXCEPT ![j] = FALSE]
    /\ vm' = [vm EXCEPT ![j] = TRUE]
    /\ agent' = [agent EXCEPT ![j] = IF @ = "creating" THEN "using" ELSE @]
    /\ UNCHANGED <<status, pc, todo, job>>

\* The end of BaseAgent._context: LimaSandboxProvider.stop, if there's a sandbox. It runs
\* `limactl delete --force` even if `limactl stop` fails. _context ignores the error.
\* The agent also gets here at its next step when the run or reply is cancelled, a run
\* times out, or the API is stopping.
StopSandbox(j) ==
    /\ agent[j] \in {"working", "using"} \cup
         (IF Variant = "stop_while_creating" THEN {"creating"} ELSE {})
    /\ IF Variant = "save_before_stop"
         THEN /\ status' = IF status[j] \in Unfinished
                             THEN [status EXCEPT ![j] = "ended"] ELSE status
              /\ UNCHANGED vm
         ELSE /\ \/ vm' = [vm EXCEPT ![j] = FALSE]
                 \/ Variant = "no_delete_if_stop_fails" /\ UNCHANGED vm
              /\ UNCHANGED status
    /\ agent' = [agent EXCEPT ![j] = "stopped"]
    /\ UNCHANGED <<clone, pc, todo, job>>

\* RunStore.finish_run (which skips ended runs), or ChatStore.finish_reply, fail_reply or
\* cancel_running_reply
SaveResult(j) ==
    /\ agent[j] = "stopped"
    /\ IF Variant = "save_before_stop"
         THEN vm' = [vm EXCEPT ![j] = FALSE] /\ UNCHANGED status
         ELSE /\ status' = IF status[j] \in Unfinished
                             THEN [status EXCEPT ![j] = "ended"] ELSE status
              /\ UNCHANGED vm
    /\ agent' = [agent EXCEPT ![j] = "exited"]
    /\ job' = Free(j)
    /\ UNCHANGED <<clone, pc, todo>>

\* ChatService._reply when the API is stopping: it leaves the reply running for the next
\* API's ChatService.start
LeaveReply(c) ==
    /\ agent[c] = "stopped"
    /\ agent' = [agent EXCEPT ![c] = "exited"]
    /\ job' = Free(c)
    /\ UNCHANGED <<status, clone, vm, pc, todo>>

------------------------------------------------------------------------------
\* A worker or API stops. This also covers normal stops: an API that's stopping waits for
\* its reply's thread (StopSandbox, then SaveResult or LeaveReply), and Ctrl-C lets a
\* worker's run finish. On SIGTERM, worker.py: _kill_group kills the worker with its
\* commands, including a clone. A process that dies on its own, such as when it runs out
\* of memory, leaves its clone running (see LateCommand). The OS releases its lock.
\* ChatService.stop waits for every reply's thread.
StopHost(h) ==
    /\ pc[h] # "off"
    /\ pc' = [pc EXCEPT ![h] = "off"]
    /\ todo' = [todo EXCEPT ![h] = {}]
    /\ job' = [job EXCEPT ![h] = None]
    /\ LET lost == IF job[h] # None /\ agent[job[h]] \in Alive THEN {job[h]} ELSE {} IN
         /\ agent' = [j \in Jobs |-> IF j \in lost THEN "crashed" ELSE agent[j]]
         /\ IF LateCommand \/ (Variant = "kill_worker_only" /\ h \in Workers)
              THEN UNCHANGED <<clone, vm>> ELSE KillClones(lost)
    /\ UNCHANGED status

------------------------------------------------------------------------------
\* The user, through the API: core/tasks/store.py and core/chats/store.py. A retry is like
\* another run.

\* TaskStore.cancel_task and ChatStore.cancel_reply. The agent stops at its next step,
\* which is StopSandbox, then SaveResult.
Cancel(j) ==
    /\ status[j] \in {"pending", "running"}
    /\ status' = [status EXCEPT ![j] = IF @ = "pending" THEN "ended" ELSE "cancelling"]
    /\ UNCHANGED <<agent, clone, vm, pc, todo, job>>

\* TaskStore.delete_task and ChatStore.delete_chat
Delete(j) ==
    /\ status[j] \in {"pending", "ended"} \cup (IF Variant = "delete_running" THEN {"running"} ELSE {})
    /\ status' = [status EXCEPT ![j] = "deleted"]
    /\ UNCHANGED <<agent, clone, vm, pc, todo, job>>

\* core/sandbox/cleanup.py: Sandbox.delete, which the user can run at any time, without a
\* lock. It doesn't write to the DB. Its checks were made earlier, and only make it delete
\* less, so they're left out.
CleanUpSandbox(j) ==
    /\ vm[j]
    /\ vm' = [vm EXCEPT ![j] = FALSE]
    /\ UNCHANGED <<status, agent, clone, pc, todo, job>>

Next ==
    \/ \E h \in Hosts : StartHost(h)
    \/ \E h \in Hosts : TakeLock(h)
    \/ \E h \in Hosts : List(h)
    \/ \E h \in Hosts, j \in Jobs : DiscardInterrupted(h, j)
    \/ \E h \in Hosts : FinishDiscarding(h)
    \/ \E h \in Hosts : EndInterrupted(h)
    \/ \E w \in Workers, r \in Runs : StartNextRun(w, r)
    \/ \E a \in Apis, c \in Replies : ClaimReply(a, c)
    \/ \E j \in Jobs : StartClone(j)
    \/ \E j \in Jobs : FinishClone(j)
    \/ \E j \in Jobs : StopSandbox(j)
    \/ \E j \in Jobs : SaveResult(j)
    \/ \E c \in Replies : LeaveReply(c)
    \/ \E h \in Hosts : StopHost(h)
    \/ \E j \in Jobs : Cancel(j)
    \/ \E j \in Jobs : Delete(j)
    \/ \E j \in Jobs : CleanUpSandbox(j)

Spec == Init /\ [][Next]_vars
=============================================================================
