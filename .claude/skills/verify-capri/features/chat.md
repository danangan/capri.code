# Chat

A user can chat with the agent, see the tools it used and any failures, copy or retry replies, and reopen, rename or delete the chat.

## Sub-features

- `chat-create` starts a chat without a repository.
- `chat-model` uses the model chosen under the new chat's message box, and shows it under the chat's message box, on the right, next to `Chat options`.
- `chat-tool` shows a reply and its tool steps.
- `chat-git-command` runs a git command through `run_github_command`: the tool adds credentials or the identity to the git invocations only, so redirects, globs, variables and `$(...)` in the rest of the command still work.
- `chat-create-task` lets the agent create a task from the chat, with the same fields and checks as the task form, and refuses a field the form refuses.
- `chat-read-tasks` lets the agent look up a task it set up: list the workspace's tasks, read one, list its runs, read a run and page its logs. All read-only, so a reply can't start, cancel, edit or delete a task.
- `chat-confirm-task` asks for confirmation before the agent creates or edits a task, shows a summary of the action and fields, and only applies it when confirmed.
- `chat-title` names the chat with the LLM after its first reply.
- `chat-copy` copies a successful reply.
- `chat-follow-up` sends another message in the same chat.
- `chat-fail` shows why a reply failed.
- `chat-retry` sends the last message again after a failed reply.
- `chat-busy` shows that a reply is running, and blocks sending and deleting on the chat page until it ends.
- `chat-stop` stops a running reply, which shows `The reply was stopped` and is saved as `failed`.
- `chat-rename` renames a chat from `Chat options`.
- `chat-pin` pins and unpins a chat from `Chat options` on its page.
- `chat-model-blank` refuses a blank model in the API.
- `chat-history` reopens a saved chat.
- `chat-delete` deletes a chat from `Chat options`, after confirmation.

## How to get to it (user POV)

- Choose `New chat` in the sidebar, then choose `Send` or press Enter.
- Choose a chat under `Recent chats` in the sidebar.
- Choose `Chats`, then a chat.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).

Steps:

- **Open a new chat.** Choose `New chat`. Run `v click link "New chat"`, `v wait "verify-model (default)"` and `v wait "No repository"`. The message box is in the middle of the page. Under it, no repository and the default model are selected.
- **Send with the button.** Choose another model, enter a message and choose `Send`. Run `v click combobox "Model"`, `v click option "verify-model-2"`, `v fill "Message" "Work this out [calc]"`, `v capture chat/before` and `v click button "Send"`. The chat opens.
- **Check the reply and tool.** Wait for the reply. Run `v wait "Stub reply: calculator returned 42" 30`, `v wait "verify-model-2"`, `v click-text "1 step"`, `v wait "calculator 6*7"`, `v capture chat/reply` and `v db "SELECT title, model FROM chats"`. The message box shows the model, and the page shows the calculator's result and one step. `title` is `Work this out [calc]` and `model` is `verify/verify-model-2`.
- **Copy the reply.** Run `v click button "Copy reply"`, `v wait "Copied"` and `v capture chat/copied`. The button says `Copied`.
- **Send with Enter.** Enter a follow-up message and press Enter. Run `v fill "Message" "And a plain one"`, `v press Enter`, `v wait "Stub reply: ok" 30` and `v capture chat/follow-up`. Both replies are in the chat.
- **Show a failure.** Send a message that fails. Run `v fill "Message" "Now break [fail]"`, `v press Enter`, `v wait "Stub LLM failure" 30`, `v wait "Retry"` and `v capture chat/failed`. The error replaces the third reply, with `Retry` under it.
- **Retry it.** Run `v click-first button "Retry"`, `v wait "Retry" 30`, `v capture chat/retried` and `v db "SELECT COUNT(*) AS messages FROM chat_messages WHERE content = 'Now break [fail]'"`. The message is sent again and fails again. `messages` is 2.
- **Check the saved data.** Run `v db "SELECT role, content, status, steps FROM chat_messages ORDER BY id"` and `v logs llm`. The database has eight messages. The assistant's statuses are `success`, `success`, `failed` and `failed`, and only the first reply has a step. The log has two `calc` requests, one `title`, one `plain` and two `fail`, all with `verify-model-2`.
- **Wait during a reply.** Run `v fill "Message" "Take your time [slow]"`, `v press Enter`, `v wait "Working…" 30`, `v snapshot`, `v wait "Stub reply: slow" 150`, `v capture chat/slow` and `v db "SELECT role, status FROM chat_messages ORDER BY id DESC LIMIT 2"`. During the reply, the page shows `Working…` and `Stop` replaces `Send`. Both new rows are `success`, and they're only saved once the reply ends.
- **Delete during a reply.** Run `v click link "New chat"`, `v fill "Message" "Delete me [slow]"`, `v press Enter`, `v wait "Working…" 30`, `v click button "Chat options"`, `v click button "Delete"`, `v wait "A reply in progress stops"`, `v capture chat/delete-replying`, `v click button "Delete"`, `v gone "Working…"`, `v capture chat/deleted-replying` and `v db "SELECT COUNT(*) AS messages FROM chat_messages WHERE content LIKE 'Delete me%'"`. The dialog warns that the reply stops and the sandbox is deleted. The chat and its messages are gone, with `messages` 0.
- **Rename it.** Reopen the first chat, since the last one was deleted. Run `v click link "Work this out [calc]"`, `v wait "Stub reply: calculator returned 42"`, `v click button "Chat options"`, `v click button "Rename"`, `v fill "Title" "Calculator check"`, `v capture chat/rename`, `v click button "Save"`, `v wait "Calculator check"` and `v db "SELECT title FROM chats"`. The sidebar shows the new title. The chat page has no visible title. `title` is `Calculator check`.
- **Pin it from its page.** Run `v click button "Chat options"`, `v click button "Pin"`, `v wait "Pinned items"`, `v capture chat/pinned`, `v click button "Chat options"`, `v click button "Unpin"` and `v gone "Pinned items"`. The chat is listed under `Pinned items`, then isn't.
- **Refuse a blank model.** The page can't send one, so check the API. Run `CHAT=$(v db "SELECT id FROM chats WHERE title = 'Calculator check'" | jq -r '.[0].id')` and `v api PATCH "/chats/$CHAT/model" '{"model":"  "}'`. It's 422 with `model must not be empty`.
- **Stop a reply.** Run `v fill "Message" "Stop me [slow]"`, `v press Enter`, `v wait "Working…" 30`, `v click button "Stop"`, `v wait "The reply was stopped" 150`, `v capture chat/stopped` and `v db "SELECT role, status, content FROM chat_messages ORDER BY id DESC LIMIT 2"`. The reply is replaced by `The reply was stopped` with `Retry`, and it's saved as `failed`.
- **Reopen from history.** Choose `All chats`, then the chat. Run `v click link "All chats"`, `v wait "Stub reply: calculator returned 42"` (the row previews the latest reply), `v open "Calculator check"`, `v wait "Stub reply: calculator returned 42"` and `v capture chat/history`. The saved messages are shown.
- **Reopen from recent chats.** Open a new chat, then the recent one. Run `v click link "New chat"`, `v click link "Calculator check"` and `v wait "Stub reply: calculator returned 42"`. The same chat opens.
- **Delete it.** Choose `Chat options`, `Delete`, then confirm. Run `v click button "Chat options"`, `v click button "Delete"`, `v wait "Delete this chat?"`, `v capture chat/delete-confirm`, `v click button "Delete"` and `v wait "Connect GitHub to choose repositories"`. The new chat page opens.
- **Check it was deleted.** Open the history. Run `v click link "All chats"`, `v wait "No chats yet."`, `v capture chat/deleted` and `v db "SELECT (SELECT COUNT(*) FROM chats) AS chats, (SELECT COUNT(*) FROM chat_messages) AS messages"`. The history is empty and both counts are 0.
- **Create a task from chat.** Open a new chat, and pick the default model under the message box, `verify/verify-model`, so the task's model is one the run's LLM provider has. Run `v click-nav link "New chat"`, `v click combobox "Model"`, `v click option "verify-model (default)"`, `v fill "Message" "Set this up for me [create-task]"`, `v press Enter`, `v wait "Confirm action" 30`, `v wait "create_task"`, `v capture chat/create-task-confirm`, `v click button "Confirm"`, `v wait "Stub reply: created" 30`, `v click-text "1 step"`, `v wait "create_task"`, `v capture chat/create-task` and `v db "SELECT title, instruction, repos, model, timeout_minutes FROM tasks"`. Before it runs, the page shows a confirmation with the action and the fields. After `Confirm`, the reply carries the task's ID and title, the step names `create_task`, and the database has one task: title `Patch versions [create-task]`, repos `["example/repo"]`, model `verify/verify-model` and `timeout_minutes` 20.
- **Cancel a task action.** Run `v fill "Message" "Set this up for me [create-task]"`, `v press Enter`, `v wait "Confirm action" 30`, `v click button "Cancel"`, `v wait "Stub reply" 30` and `v db "SELECT COUNT(*) AS tasks FROM tasks"`. The prompt goes away, no second task is created, and the agent carries on.
- **See it in the task list.** Run `v click link "All tasks"`, `v wait "Patch versions [create-task]"` and `v capture chat/create-task-listed`. The new task is in the history, waiting to run.
- **Ask about it.** In a chat, ask which tasks there are. Run `v click link "New chat"`, `v click combobox "Model"`, `v click option "verify-model (default)"`, `v fill "Message" "Which tasks are there [tasks]"`, `v press Enter`, `v wait "Stub reply: tasks" 30`, `v click-text "1 step"`, `v wait "list_tasks"`, `v capture chat/read-tasks` and `v db "SELECT COUNT(*) AS tasks FROM tasks"`. The reply lists the workspace's tasks, with the task the chat created, and the step names `list_tasks`. `tasks` is still 1: reading changes nothing.

## Gotchas

- During a reply, `Stop` replaces `Send`. After `Stop`, the button says `Stopping…` and sending stays disabled until the stopped reply is saved. The API cancels the reply at once, so `Stopping…` can be gone before a step sees it.
- A chat can be deleted during a reply. The reply stops without being saved, then deletes the chat's sandbox. The stub never makes a sandbox, so VM deletion isn't covered here; `test_deleting_a_chat_stops_its_reply` in `backend/tests/chats/test_chat.py` checks the folder.
- A reply's messages are only saved when it ends, so `v db` shows nothing for it until then.
- The confirmation's `Delete` button has the same name as the menu item that opens it. Wait for the question before choosing it.
- The stub only answers `[slow]` after 2 minutes. Wait for it before renaming or deleting the chat.
- The stub's title is the first line of the first message, so the title doesn't change. The `title` request in `v logs llm` shows that it was asked for.
- `Copy` is only on successful replies with content. A failed, stopped or interrupted reply has `Retry` instead. `Retry` is only on the last failed reply, so at most one is shown. While it's sent again, it says `Retrying…`; the stub fails at once, so it can be gone before a step sees it, and `v wait "Retry"` matches both.
- A repository can't be chosen under the message box, because GitHub isn't set up. Report that path as not verified.
- A reply on the page doesn't prove that the tool ran. Also check its step and the two `calc` requests.
- `create_task` needs a model, and the stub sends the chat's `verify/verify-model`, which the run's LLM provider has. A model it doesn't have is accepted, since the form accepts one too, and the task fails when it runs; the step doesn't wait for the run.
- A refused field comes back to the agent as an error rather than a `422`, so the chat shows the step's error, not a form message. The `create-task` step doesn't cover that path; `test_create_refuses_what_the_api_refuses` in `backend/tests/tasks/test_task_tools.py` does.
- The confirmation prompt is only shown while the reply is running. After confirming or cancelling, the prompt disappears; the tool result is what shows whether it ran.
- The stub never asks for a git command, so `chat-git-command` is only covered by `test_creds_leave_the_rest_of_the_command_as_written` and `test_redirections_and_expansions_keep_working` in `backend/tests/agent/test_git_tool.py`, which run the real tool against `sh`. Report it as not verified live.
- A pull request the chat opens ends with `Authored by: Capri` and `Chat: [<5 characters>](capri://chats/{chat id})`. The stub never opens one, so it's unverified live: `test_signature_lines_link_the_full_id_and_show_five_characters` and `test_agent_prompts_end_with_their_signature` in `backend/tests/agent/test_signature.py` cover it, and `test_agent_prompt_signature_follows_the_setting` covers `Task/Chat info in Pull Request` leaving only the author line.
- Pushes only work through `run_github_command`, which adds the token, and it refuses git run any way it can't check ([guard.py](../../../../backend/src/capri/core/git/guard.py)). The stub never asks for one, so no step shows a refusal: `test_refused_commands_never_run` and `test_refusals_say_why` in `backend/tests/agent/test_git_tool.py` cover them. Report it as not verified live.
- New chat shows one line under its controls: `Connect GitHub to choose repositories` while GitHub isn't set up, as in every run here, or the hint about choosing a repository once it is. The second isn't covered.
- A chat's page has the same header bar as the other pages, with the chat's title as its heading, which follows a rename.
