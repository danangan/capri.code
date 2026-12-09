# Theme

A user can use the light or dark theme, or follow the system's theme. The choice is kept after a reload, and every page can be used in a small window.

## Sub-features

- `theme-system` follows the system, including when it changes.
- `theme-choose` uses the light or dark theme, whatever the system's theme is.
- `theme-saved` keeps the choice after a reload.
- `theme-code` shows code blocks and links clearly in both themes.
- `theme-small` keeps every option usable in a small window.

## How to get to it (user POV)

- Choose `System theme`, `Light theme` or `Dark theme` at the bottom of the sidebar. In a small window, choose `Menu` first.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).

Steps:

- **Follow the system.** Change the system's theme. Run `v click link "New chat"`, `v wait "verify-model (default)"`, `v system-theme dark`, `v capture theme/system-dark`, `v system-theme light` and `v capture theme/system-light`. The page changes both times, and `System theme` is selected.
- **Choose dark.** Choose `Dark theme` while the system's theme is light. Run `v click button "Dark theme"` and `v capture theme/dark`. The page is dark, and `Dark theme` is selected.
- **Show code in dark.** Send a message. Run `v fill "Message" "Show a function [code]"`, `v click button "Send"`, `v wait "Stub reply: code" 30` and `v capture theme/code-dark`. The code block is darker than the page and as wide as the message column, and the link is brand pink, not blue.
- **Keep the choice.** Reload the page. Run `v reload`, `v wait "Stub reply: code"` and `v capture theme/reloaded`. It's still dark.
- **Choose light.** Choose `Light theme` while the system's theme is dark. Run `v system-theme dark`, `v click button "Light theme"` and `v capture theme/code-light`. The page is light, with a light code block. Nothing still has dark colors.
- **Follow the system again.** Choose `System theme`. Run `v click button "System theme"` and `v capture theme/system-again`. The page is dark.
- **Check the title bar's theme.** Run `v logs browser`. The `windowTheme` values are `null`, `dark`, `dark`, `light` and `null`, where `null` means the system's theme.
- **Use a small window.** Make the window narrower, then as small as the app allows. Run `v resize 900 700`, `v click link "New chat"`, `v wait "Choose a repository to let the agent work on it"`, `v capture theme/medium`, `v resize 480 600`, `v capture theme/small-new-chat`, `v click button "Menu"`, `v click link "Show a function [code]"`, `v wait "Stub reply: code"`, `v capture theme/small-chat`, `v click button "Menu"`, `v click button "Light theme"`, `v capture theme/small-menu`, `v click link "New task"`, `v wait "Task options"` and `v capture theme/small-task`. On the new chat page, the repository and model controls are right under the message box, and wrap at 480 px. Nothing is wider than the window, only code blocks and tables scroll sideways, and the chat's message box is visible. The rest can be reached by scrolling.

## Gotchas

- These steps mostly check how pages look, so **open every screenshot.** Passing commands don't prove that the colors are right.
- `v wait` doesn't check whether text is scrolled out of view.
- `v system-theme` only changes what the page sees. `windowTheme` shows what the app asked for, not that the title bar changed. Check that in the desktop app.
- In the desktop app on macOS, choosing a theme also changes what the page sees as the system's theme, until `System theme` is chosen. This isn't tested here.
- The reload step doesn't restart the app.
