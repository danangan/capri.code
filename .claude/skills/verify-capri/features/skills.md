# Skills

A user adds folders on their computer. Capri indexes the `SKILL.md` files in them, keeping each one's name, description and location, and the agent finds and reads them with `list_all_skills`, `find_skills` and `load_skills`. **The `Browse…` folder picker can't be used in this setup, since the Tauri shell is replaced.**

## Sub-features

- `skill-folder-add` indexes a folder and its subfolders, skipping hidden folders and `node_modules`. A `SKILL.md` without front matter or a description is left out, and the page lists it under a warning that a `SKILL.md` needs front matter, kept until a scan picks the file up. A skill without a `name` is named after its folder, and each card shows when a scan last saw it.
- `skill-folder-invalid` refuses a relative path, a missing folder or a file.
- `skill-folder-rescan` picks up added and removed `SKILL.md` files. A folder that's gone keeps its place, with no skills.
- `skill-folder-remove` removes the folder and its skills, but not its files.
- `skill-search` filters the skills by what's typed in `Search skills`, and says when nothing matches.
- `skill-use` lets the agent list the skills with `list_all_skills`, search them with `find_skills`, by name and description, and read one with `load_skills`, in chats and tasks. The system prompt only says that they exist. `load_skills` reads the file when it's called, so edits show without a rescan. It lists the skill's other files, and reads one given as `file`, but nothing outside the skill's folder.
- `skill-folder-browse` opens the native folder picker. **This isn't available here.**

## How to get to it (user POV)

- Choose `Skills` in the sidebar, below `Tasks`.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- The folder is [fixtures/skill-folder](../fixtures/skill-folder/). It has `review-code`, with `references/checklist.md`, `write-docs` (named after its folder), and a `SKILL.md` with no front matter. Its files are named `SKILL.fixture.md`, so a Capri that indexes this repo's `.claude/skills` doesn't pick them up.
- From the repo root, copy it to a temporary folder and give the files their real name: `FIXTURES=$(cd "$(mktemp -d)" && pwd -P)`, `cp -R .claude/skills/verify-capri/fixtures/skill-folder/. "$FIXTURES"` and `for f in $(find "$FIXTURES" -name SKILL.fixture.md); do mv "$f" "${f%.fixture.md}.md"; done`. For the rescan steps, make a folder with `EXTRA=$(cd "$(mktemp -d)" && pwd -P)`. `pwd -P` gives the path Capri stores.

Steps:

- **Open the page.** Run `v click link "Skills"`, `v wait "No skills yet."` and `v capture skills/empty`.
- **Refuse a bad path.** Run `v fill "Folder" "relative/path"`, `v click button "Add folder"`, `v wait "Give the folder's full path"`, `v fill "Folder" "$FIXTURES/missing"`, `v click button "Add folder"` and `v wait "The folder can't be opened"`. Nothing is added.
- **Add the folder.** Run `v fill "Folder" "$FIXTURES"`, `v click button "Add folder"`, `v wait "Use it for review-code"`, `v wait "Use it to write documentation"`, `v wait "A SKILL.md needs front matter"`, `v wait "$FIXTURES/broken/SKILL.md"`, `v wait "2 skills"`, `v wait "Last seen"`, `v capture skills/added` and `v db "SELECT name, description, location, folder, last_seen_at != '' AS seen FROM skills ORDER BY name"`. There are two skills, both seen, and the warning names `broken/SKILL.md`. Run `v db "SELECT problems FROM skill_folders"` and it lists that file, so it outlives the scan that found it.
- **Search the skills.** Run `v fill "Search skills" "review"`, `v wait "review-code"`, `v gone "Use it to write documentation"`, `v capture skills/search`, `v fill "Search skills" "nothing-like-this"`, `v wait "No skills match your search."` and `v fill "Search skills" ""`. Only `review-code` is listed for `review`, and nothing for the other.
- **Use it in a chat.** Run `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Review this [skill]"`, `v click button "Send"`, `v wait "Check the tests first" 30`, `v wait "references/checklist.md"`, `v wait "2 steps"` and `v capture skills/chat`. The agent searched with `find_skills`, then read the file with `load_skills`, which listed the skill's other file.
- **Use it in a task.** Run `v api POST /tasks '{"instruction":"Task with a skill [skill]","model":"verify/verify-model"}'`, `v click link "All tasks"`, `v open "Task with a skill"`, `v wait "Check the tests first" 90`, `v db "SELECT log LIKE '%review-code%' AS listed, log LIKE '%find_skills%' AS has_find_skills FROM logs WHERE log LIKE '%\"type\":\"system\"%'"` and `v capture skills/task`. `listed` is 0 and `has_find_skills` is 1.
- **Fix a left-out file.** Give `$FIXTURES/broken/SKILL.md` front matter with a `name: fixed-skill` and a `description: Was left out`, run `v click link "Skills"`, `v click button "Rescan folders"`, `v wait "3 skills"`, `v wait "Was left out"`, `v gone "A SKILL.md needs front matter"` and `v db "SELECT problems FROM skill_folders"`. The warning is gone, since a scan indexed the file, and `problems` is `[]`. The file's path is still shown, as `fixed-skill`'s location.
- **Rescan.** Write `$EXTRA/notes/SKILL.md` with `name: release-notes` and `description: Write release notes` in its front matter. Run `v click link "Skills"`, `v fill "Folder" "$EXTRA"`, `v click button "Add folder"`, `v wait "Write release notes"`, then delete `$EXTRA/notes`, and run `v click button "Rescan folders"`, `v gone "Write release notes"` and `v capture skills/rescanned`. The skill is gone, and the folder stays with `0 skills`.
- **Remove a folder.** Run `v click button "Remove $EXTRA"`, `v gone "$EXTRA"`, `v click button "Remove $FIXTURES"`, `v wait "No skills yet."` and `v db "SELECT (SELECT COUNT(*) FROM skills) AS skills, (SELECT COUNT(*) FROM skill_folders) AS folders"`. Both are 0, and the fixture files are still there.
- **Open the page when it can't load.** In development, the page loads twice. Run `v click link "Settings"`, `v wait "LLM providers"`, `v fail GET /skills`, `v fail GET /skills`, `v click link "Skills"`, `v wait "Stub API failure"`, `v capture skills/not-loaded`, `v click button "Retry"` and `v wait "No skills yet."`.
- **Use a small window.** Run `v fill "Folder" "$FIXTURES"`, `v click button "Add folder"`, `v wait "Use it for review-code"`, `v resize 480 600`, `v capture skills/small` and `v resize 1200 800`. Nothing is wider than the window.

## Gotchas

- `Skills pages` only appears with more than 10 skills, and the fixtures have 2, so paging isn't covered.

- An already-used chat keeps the skills it started with until its cached agent expires (an hour). A new chat or run sees added and removed skills. Edits to a skill's file show at once, since `load_skills` reads it.
- The API rescans every folder when it starts.
- Two folders with a skill of the same name: the folder added first keeps it, and the other one says why it's left out.
- The agent can read a skill's other text files with `load_skills`, but not run them: they're on the user's computer, not in the sandbox. The stub never asks for one, so reading a file and the refusals are only covered by `uv run pytest tests/skills` in `backend/`.
