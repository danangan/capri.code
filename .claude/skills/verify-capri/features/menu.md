# Menu

A user can start a chat or task, and open the history, skills and settings.

## Sub-features

- `menu-links` opens each page and shows which one is open.
- `menu-history` opens chat and task history from `All chats` and `All tasks`, at the end of each recent list.
- `menu-settings` opens settings from `Settings` at the bottom of the sidebar, and each settings page from the tabs on the page.
- `menu-recent` shows the 5 latest chats and tasks that aren't pinned, highlights the open one, and opens and closes each list, which stays open or closed after a reload.
- `menu-recent-order` lists recent tasks by their latest change.
- `menu-pin-task` pins a task from its page.
- `menu-pinning` pins chats and tasks, keeps them after a reload, reorders them by dragging, and unpins or deletes them from the pinned list.
- `menu-small` puts the menu in a drawer in a small window.
- `menu-item-menu` opens a row's options from its `Options` button or by right-clicking the row. A chat's has `Rename`, a task's has `Edit`, and a pinned item's has `Move up` and `Move down` where it can move, which ⌥↑ and ⌥↓ also do on a focused pinned item.
- `menu-icons` gives each chat row a chat icon, so chat and task titles line up. A long pinned list scrolls on its own.
- `menu-palette` opens with ⌘K (Ctrl+K in the browser) and searches pages, chats and tasks; Enter opens the one chosen.
- `menu-shortcuts` opens a new chat with ⌘N and a new task with ⇧⌘N.
- `menu-hide` hides the sidebar with ⌘B or its `Hide sidebar` button, shows it again with `Show sidebar`, and keeps it hidden after a reload. Dragging its right edge resizes it, which isn't covered.

## How to get to it (user POV)

- Use the menu at the top of the sidebar: `New chat`, `New task` and `Skills`, in that order. Below it are `Pinned items`, `Recent chats` (ending with `All chats`) and `Recent tasks` (ending with `All tasks`). `Usage`, `Settings` and the theme are at the bottom.
- The settings page has `General`, `API integrations` and `Secrets` tabs.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).

Steps:

- **Check the order.** Run `v snapshot` and `v capture menu/start`. The menu is in the order above. `All chats` and `All tasks` are shown even with no chats or tasks. `Usage` and `Settings` are links in the `App` navigation.
- **Open the chat history.** Choose `All chats`. Run `v click link "All chats"`, `v wait "No chats yet."` and `v capture menu/chat`. `All chats` is highlighted, with the brand-colored bar.
- **Open the task history.** Choose `All tasks`. Run `v click link "All tasks"`, `v wait "No tasks yet."` and `v capture menu/task`. Only `All tasks` is highlighted.
- **Open the other pages.** Choose each one. Run `v click-nav link "New chat"`, `v wait "Connect GitHub to choose repositories"`, `v click-nav link "New task"`, `v wait "Task options"`, `v click link "Settings"`, `v wait "LLM providers"` and `v capture menu/settings`. Each page opens. `Settings` is highlighted, and the `General` tab is selected. `Skills` opens the skills page and says `No skills yet.`.
- **Open every settings page.** Run `v click link "API integrations"`, `v wait "No API integrations yet"`, `v snapshot` and `v capture menu/api-integrations`, then the same for `Secrets`. Each page's heading is its name, its tab is selected, and `Settings` stays highlighted in the sidebar.
- **Open the API integration form.** Run `v click link "New API integration"`, `v wait "Authentication method"` and `v capture menu/api-integration-form`. The `API integrations` tab stays selected.
- **Use the recent lists.** Run `v api POST /chats '{"message":"Talk about menus","model":"verify/verify-model"}'`, `for i in 1 2 3 4 5 6; do v api POST /tasks "{\"instruction\":\"Recent job $i\",\"repos\":[\"verify/example\"],\"schedule\":\"0 9 * * 1\",\"model\":\"verify/verify-model\"}"; done`, `v click link "New task"`, `v wait "Recent job 6" 15`, `v wait "Recent job 2"`, `v gone "Recent job 1"`, `v click link "Talk about menus"`, `v wait "Stub reply: ok" 30`, `v click-text "Stub reply: ok"`, `v capture menu/recent`, `v click link "New task"`, `v click button "Recent chats"`, `v gone "Talk about menus"`, `v wait "Recent job 6"`, `v click button "Recent tasks"`, `v gone "Recent job 6"`, `v snapshot`, `v capture menu/recent-closed`, `v click button "Recent chats"`, `v wait "Talk about menus"`, `v click button "Recent tasks"`, `v wait "Recent job 6"`, `v click button "Recent tasks"`, `v gone "Recent job 6"`, `v reload`, `v wait "Talk about menus"`, `v gone "Recent job 6"`, `v click button "Recent tasks"` and `v wait "Recent job 6"`. Only the latest 5 tasks are listed, and the open chat is highlighted. Each list closes and opens separately, and keeps that after a reload.
- **Pin a chat and a task.** After creating the recent items, run `v click-first button "Options for Talk about menus"`, `v click button "Pin"`, `v wait "Pinned items"`, `v click-first button "Options for Recent job 6"`, `v click button "Pin"` and `v capture menu/pinned`. **Pinned items** lists both, above the recent lists. Neither is in `Recent chats` or `Recent tasks` any more, and `v wait "Recent job 1" 15` shows the next task taking the pinned one's place. Open the pinned chat and capture `menu/pinned-open`; its link stays active. Run `v reload`, `v wait "Pinned items"`, `v restart api`, `v wait "Pinned items"` and `v db "SELECT title, pinned, pinned_at IS NOT NULL AS has_pinned_at FROM chats UNION ALL SELECT title, pinned, pinned_at IS NOT NULL FROM tasks WHERE pinned = 1"`. Both stay pinned after the reload and API restart.
- **Rename, edit and move from the menu.** With the chat and the task pinned, run `v click-first button "Options for Talk about menus"`, `v click button "Rename"`, `v fill "Title" "Menu talk"`, `v click button "Save"`, `v wait "Menu talk"` and `v db "SELECT title FROM chats"`. Then `v click-first button "Options for Menu talk"`, `v click button "Move down"`, `v snapshot` and `v click-first button "Options for Recent job 6"`, `v click button "Edit"` and `v wait "Save changes"`. The chat is renamed in the database and both lists, it moves below the task, and the task's `Edit` opens its edit page. Rename it back to `Talk about menus` the same way before the next step.
- **Reorder the pinned items.** Drag the task above the chat, holding it there past a sidebar refresh. Run `v drag "Scheduled Recent job 6" "Talk about menus" 6`, `v capture menu/pinned-reordered`, `v reload`, `v wait "Pinned items"`, `v snapshot` and `v db "SELECT title, pinned_at FROM chats WHERE pinned = 1 UNION ALL SELECT instruction, pinned_at FROM tasks WHERE pinned = 1 ORDER BY pinned_at"`. The task is listed first, before and after the reload, and its `pinned_at` is earlier than the chat's.
- **Unpin and delete from the pinned list.** Run `v click-first button "Options for Talk about menus"`, `v click button "Unpin"`, `v api GET "/chats?pinned=true"`, `v click-first button "Options for Recent job 6"` and `v click button "Unpin"`. The section disappears after the last unpin. Pin the chat again, choose **Delete** from its pinned item's options, confirm the dialog, and run `v db "SELECT count(*) AS chats FROM chats"`. Deleting removes it from the pinned list and from the database.
- **Order recent tasks by their latest change.** `Recent job 1` isn't in the 5 recent tasks. Run `v click link "All tasks"`, `v open "Recent job 1"`, `v click link "Edit"`, `v fill "Instruction" "Recent job 1 edited"`, `v click button "Save changes"`, `v click link "New task"`, `v wait "Recent job 1 edited" 15` and `v snapshot`. It's now first in `Recent tasks`.
- **Pin a task from its page.** Run `v click link "Scheduled Recent job 1 edited"`, `v click button "Pin task"`, `v wait "Pinned items"`, `v snapshot`, `v capture menu/pin-task-page`, `v click button "Unpin task"` and `v gone "Pinned items"`. The button is pressed while it's pinned, and the task is listed under `Pinned items` until it's unpinned.
- **Jump with the palette.** After the recent lists exist, run `v press Control+k`, `v wait "Pages"`, `v fill "Search pages, chats and tasks" "menus"`, `v wait "Talk about menus"`, `v capture menu/palette`, `v press Enter` and `v wait "Stub reply: ok" 30`. The chat opens. Then `v press Control+k`, `v fill "Search pages, chats and tasks" "usage"`, `v press Enter` and `v wait "Tokens used in the last 7 days" 15`: pages are listed too.
- **Use the shortcuts.** Run `v press Control+n`, `v wait "Connect GitHub to choose repositories"`, `v press Control+Shift+N` and `v wait "Task options"`. Each opens its page.
- **Hide the sidebar.** Run `v press Control+b`, `v gone "Recent tasks"`, `v capture menu/hidden`, `v reload`, `v wait "Task options"`, `v gone "Recent tasks"`, `v click button "Show sidebar"`, `v wait "Recent tasks"`, `v click button "Hide sidebar"`, `v gone "Recent tasks"`, `v press Control+b` and `v wait "Recent tasks"`. It stays hidden after a reload, and both the buttons and ⌘B toggle it.
- **Use a small window.** Make the window as small as the app allows. Run `v resize 480 600`, `v gone "New chat"`, `v capture menu/small`, `v click button "Menu"`, `v wait "Settings"`, `v snapshot`, `v capture menu/drawer`, `v click link "All tasks"`, `v gone "New chat"`, `v wait "verify/example"` and `v capture menu/drawer-closed`. The page uses most of the window. The menu is a drawer with every link, and nothing is wider than the window. Choosing a page closes it.
- **Close the drawer in other ways.** Run `v click button "Menu"`, `v wait "New chat"`, `v press Escape`, `v gone "New chat"`, `v capture menu/drawer-focus`, `v press Enter`, `v wait "New chat"`, `v click link "All tasks"`, `v gone "New chat"`, `v click button "Menu"`, `v wait "New chat"`, `v resize 1200 800`, `v click link "New chat"`, `v wait "Connect GitHub to choose repositories"` and `v capture menu/wide`. Escape closes it and focuses the menu button, so Enter opens it again. Choosing the page that's already open also closes it. In a wide window, it's closed and the normal menu works.

## Gotchas

- `v` has no right-click, so opening a row's options by right-clicking isn't covered. Dragging the sidebar's edge to resize it isn't covered either.

- A link under the pointer looks different, which can hide its highlight. Click something else before the capture.
- The limit of 5 chats and an open task's highlight in the recent lists aren't covered.
- Each recent row's `Options` menu can pin or delete it. The pinned rows have the same menu, with **Unpin** instead.
- Use exact names. `All chats` and `All tasks` are links, while `Recent chats` and `Recent tasks` are buttons that open and close those lists. An empty `Pinned items` isn't shown; the recent lists always are, for their `All` link.
- Whether `Pinned items` and each recent list is open is kept in the browser's local storage, so it lasts after a reload. A new run starts with all of them open.
- Errors in the recent lists can't be caused here, so they aren't covered.
- Open the screenshots to check which item is highlighted.
- Dragging here uses Chrome. Reordering in the app's own window (WebKit, with Tauri's `dragDropEnabled` off) isn't covered.
