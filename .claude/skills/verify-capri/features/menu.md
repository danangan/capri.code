# Menu

A user can start a chat or task, and open the history, skills and settings.

## Sub-features

- `menu-links` opens each page and shows which one is open.
- `menu-history` opens chat and task history from `Chats` and `Tasks`.
- `menu-settings` opens each settings page from the `Settings` submenu, without tabs.
- `menu-recent` shows the 5 latest chats and tasks, highlights the open one, and opens and closes each list.
- `menu-recent-order` lists recent tasks by their latest change.
- `menu-pin-task` pins a task from its page.
- `menu-pinning` pins chats and tasks, keeps them after a reload, reorders them by dragging, and unpins or deletes them from the pinned list.
- `menu-small` puts the menu in a drawer in a small window.

## How to get to it (user POV)

- Use the menu at the top of the sidebar. It has `New chat`, `New task`, `Chats`, `Tasks`, `Skills`, `Usage` and `Settings` (with `General`, `API integrations` and `Secrets`), in that order.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).

Steps:

- **Check the order.** Run `v snapshot` and `v capture menu/start`. The menu is in the order above. `Chats`, `Tasks`, `Skills` and `Usage` are links; only `Settings` is a submenu, and it's open.
- **Open the chat history.** Choose `Chats`. Run `v click link "Chats"`, `v wait "No chats yet."` and `v capture menu/chat`. `Chats` is highlighted, with the brand-colored bar.
- **Open the task history.** Choose `Tasks`. Run `v click link "Tasks"`, `v wait "No tasks yet."` and `v capture menu/task`. Only `Tasks` is highlighted.
- **Open the other pages.** Choose each one. Run `v click-nav link "New chat"`, `v wait "Choose a repository to let the agent work on it"`, `v click-nav link "New task"`, `v wait "Task options"`, `v click link "General"`, `v wait "LLM server"` and `v capture menu/settings`. Each page opens, and `General` is highlighted. `Skills` opens the skills page and says `No skills yet.`.
- **Open every settings page.** Run `v click link "API integrations"`, `v wait "No API integrations yet"`, `v snapshot` and `v capture menu/api-integrations`. Each page's heading is its name, and its link is highlighted.
- **Open the API integration form.** Run `v click link "New API integration"`, `v wait "Authentication method"` and `v capture menu/api-integration-form`. `API integrations` stays highlighted.
- **Close the settings submenu.** Run `v click button "Settings"`, `v snapshot`, `v capture menu/settings-closed`, `v click button "Settings"`, `v click link "General"` and `v wait "LLM server"`. When it's closed, its links are hidden, the page doesn't change, and `Settings` is highlighted. It can be opened again.
- **Use the recent lists.** Run `v api POST /chats '{"message":"Talk about menus","model":"verify-model"}'`, `for i in 1 2 3 4 5 6; do v api POST /tasks "{\"instruction\":\"Recent job $i\",\"repos\":[\"verify/example\"],\"schedule\":\"0 9 * * 1\",\"model\":\"verify-model\"}"; done`, `v click link "New task"`, `v wait "Recent job 6" 15`, `v wait "Recent job 2"`, `v gone "Recent job 1"`, `v click link "Talk about menus"`, `v wait "Stub reply: ok" 30`, `v click-text "Stub reply: ok"`, `v capture menu/recent`, `v click link "New task"`, `v click button "Recent chats"`, `v gone "Talk about menus"`, `v wait "Recent job 6"`, `v click button "Recent tasks"`, `v gone "Recent job 6"`, `v snapshot`, `v capture menu/recent-closed`, `v click button "Recent chats"`, `v wait "Talk about menus"`, `v click button "Recent tasks"`, `v wait "Recent job 6"`, `v click button "Recent chats"`, `v click button "Recent tasks"`, `v gone "Recent job 6"`, `v reload`, `v wait "Talk about menus"` and `v wait "Recent job 6"`. Only the latest 5 tasks are listed, and the open chat is highlighted. Each list closes and opens separately, and a reload opens both.
- **Pin a chat and a task.** After creating the recent items, run `v click-first button "Options for Talk about menus"`, `v click button "Pin"`, `v wait "Pinned items"`, `v click-first button "Options for Recent job 6"`, `v click button "Pin"` and `v capture menu/pinned`. **Pinned items** lists both, above the recent lists. Open the pinned chat and capture `menu/pinned-open`; its link stays active. Run `v reload`, `v wait "Pinned items"`, `v restart api`, `v wait "Pinned items"` and `v db "SELECT title, pinned, pinned_at IS NOT NULL AS has_pinned_at FROM chats UNION ALL SELECT title, pinned, pinned_at IS NOT NULL FROM tasks WHERE pinned = 1"`. Both stay pinned after the reload and API restart.
- **Reorder the pinned items.** Drag the task above the chat, holding it there past a sidebar refresh. Run `v drag "Scheduled Recent job 6" "Talk about menus" 6`, `v capture menu/pinned-reordered`, `v reload`, `v wait "Pinned items"`, `v snapshot` and `v db "SELECT title, pinned_at FROM chats WHERE pinned = 1 UNION ALL SELECT instruction, pinned_at FROM tasks WHERE pinned = 1 ORDER BY pinned_at"`. The task is listed first, before and after the reload, and its `pinned_at` is earlier than the chat's.
- **Unpin and delete from the pinned list.** Run `v click-first button "Options for Talk about menus"`, `v click button "Unpin"`, `v api GET "/chats?pinned=true"`, `v click-first button "Options for Recent job 6"` and `v click button "Unpin"`. The section disappears after the last unpin. Pin the chat again, choose **Delete** from its pinned item's options, confirm the dialog, and run `v db "SELECT count(*) AS chats FROM chats"`. Deleting removes it from the pinned list and from the database.
- **Order recent tasks by their latest change.** `Recent job 1` isn't in the 5 recent tasks. Run `v click link "Tasks"`, `v open "Recent job 1"`, `v click link "Edit"`, `v fill "Instruction" "Recent job 1 edited"`, `v click button "Save changes"`, `v click link "New task"`, `v wait "Recent job 1 edited" 15` and `v snapshot`. It's now first in `Recent tasks`.
- **Pin a task from its page.** Run `v click link "Scheduled Recent job 1 edited"`, `v click button "Pin task"`, `v wait "Pinned items"`, `v snapshot`, `v capture menu/pin-task-page`, `v click button "Unpin task"` and `v gone "Pinned items"`. The button is pressed while it's pinned, and the task is listed under `Pinned items` until it's unpinned.
- **Use a small window.** Make the window as small as the app allows. Run `v resize 480 600`, `v gone "New chat"`, `v capture menu/small`, `v click button "Menu"`, `v wait "API integrations"`, `v snapshot`, `v capture menu/drawer`, `v click link "Tasks"`, `v gone "New chat"`, `v wait "verify/example"` and `v capture menu/drawer-closed`. The page uses most of the window. The menu is a drawer with every link, and nothing is wider than the window. Choosing a page closes it.
- **Close the drawer in other ways.** Run `v click button "Menu"`, `v wait "New chat"`, `v press Escape`, `v gone "New chat"`, `v capture menu/drawer-focus`, `v press Enter`, `v wait "New chat"`, `v click link "Tasks"`, `v gone "New chat"`, `v click button "Menu"`, `v wait "New chat"`, `v resize 1200 800`, `v click link "New chat"`, `v wait "Choose a repository to let the agent work on it"` and `v capture menu/wide`. Escape closes it and focuses the menu button, so Enter opens it again. Choosing the page that's already open also closes it. In a wide window, it's closed and the normal menu works.

## Gotchas

- A link under the pointer looks different, which can hide its highlight. Click something else before the capture.
- The limit of 5 chats and an open task's highlight in the recent lists aren't covered.
- Each recent row's `Options` menu can pin or delete it. The pinned rows have the same menu, with **Unpin** instead.
- Use exact names. `Chats` and `Tasks` are links in the menu, while `Recent chats` and `Recent tasks` are buttons that open and close those lists. A list with nothing in it isn't shown.
- Reloading the page opens Settings and both recent lists again.
- Errors in the recent lists can't be caused here, so they aren't covered.
- Open the screenshots to check which item is highlighted.
- Dragging here uses Chrome. Reordering in the app's own window (WebKit, with Tauri's `dragDropEnabled` off) isn't covered.
