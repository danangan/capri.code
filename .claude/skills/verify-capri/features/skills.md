# Skills

A user can add skills from files or a public GitHub repository. The LLM finds them, and the user reviews them before they're saved. The agent uses the enabled ones when they fit. **Adding them from GitHub can't be completed in this setup, since it can't be reached.**

## Sub-features

- `skill-files` finds skills in local files, and says why files couldn't be used. If none can be, it only gives three reasons. More than 100 files, or one with over 200,000 characters, rejects all of them.
- `skill-review` shows, edits and discards them. Nothing is saved until the user chooses to.
- `skill-replace` doesn't select a skill that has a saved one's name, so it isn't replaced by accident. Renaming a selected one to a saved name keeps it selected, with a warning. The form can't save two with the same name.
- `skill-partial` keeps the skills that were saved if another one can't be, and says which one.
- `skill-load` can't add skills until the saved ones are loaded.
- `skill-use` lets the agent search the enabled skills with `find_skills`, by name and description, and get one's instructions with `load_skill`, in chats and tasks. The system prompt only says that they exist, not what they are.
- `skill-disable` and `skill-delete` stop the agent from using one, from the next reply or run. A disabled one can be enabled again, and replacing it keeps it disabled.
- `skill-github` finds skills in a public repository, folder or file.

## How to get to it (user POV)

- Choose `Skills` in the sidebar, below `Tasks`.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- The files are in [fixtures](../fixtures/).
- For `skill-github`, access to GitHub. **This isn't available.**

Steps:

- **Open the page.** Run `v click link "Skills"`, `v wait "No skills yet."` and `v capture skills/empty`. `Local files` is selected.
- **Find skills, then discard them.** Run `v upload "Files" skills.md empty.md`, `v click button "Find skills"`, `v wait "Review 2 skills" 30`, `v wait "empty.md: it's empty"`, `v capture skills/review`, `v api GET /skills`, `v click button "Discard"`, `v wait "Add skills"` and `v api GET /skills`. Both skills can be edited, and the empty file is listed as not used. Nothing is saved, before or after discarding them.
- **Save them, with an edit.** Run `v upload "Files" skills.md`, `v click button "Find skills"`, `v wait "Review 2 skills" 30`, `v click checkbox "Save write-docs"`, `v wait "Save 1 skill"`, `v fill "Instructions" "Check the tests first"`, `v capture skills/edited`, `v click button "Save 1 skill"`, `v wait "Use it for review-code"`, `v capture skills/saved` and `v db "SELECT name, content, source, enabled FROM skills"`. Only `review-code` is saved. It has the edited instructions, and it's enabled.
- **Use it in a chat.** Run `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Review this [skill]"`, `v click button "Send"`, `v wait "Check the tests first" 30`, `v wait "2 steps"` and `v capture skills/chat`. The agent searched with `find_skills`, then got the edited instructions with `load_skill`.
- **Use it in a task.** Run `v api POST /tasks '{"instruction":"Task with a skill [skill]","system_prompt":"You help with code.","model":"verify-model"}'`, `v click link "Tasks"`, `v open "Task with a skill"`, `v wait "Check the tests first" 90`, `v db "SELECT json_extract(log, '$.content') LIKE '%- review-code: Use it for review-code%' AS listed, json_extract(log, '$.content') LIKE '%Check the tests first%' AS has_instructions, json_extract(log, '$.content') LIKE '%find_skills%' AS has_find_skills FROM logs WHERE json_extract(log, '$.type') = 'system'"` and `v capture skills/task`. `listed` is 0, `has_instructions` is 0 and `has_find_skills` is 1, since the agent searches for a skill itself and only gets instructions with `load_skill`.
- **Don't replace it by accident.** This file has a skill with the same name. Run `v click link "Skills"`, `v upload "Files" skills-changed.txt`, `v click button "Find skills"`, `v wait "Saving this replaces the skill with the same name." 30`, `v wait "Save 0 skills"` and `v capture skills/replace`. It isn't selected, so it can't be saved yet.
- **Replace it.** Run `v click checkbox "Save review-code"`, `v click button "Save 1 skill"`, `v wait "Add skills"` and `v db "SELECT name, content, source FROM skills"`. There's still one skill. Its instructions and source are from the new file.
- **Rename one to a saved name.** Run `v upload "Files" skills.md`, `v click button "Find skills"`, `v wait "Review 2 skills" 30`, `v fill "Name" "review-code"`, `v wait "Save 1 skill"` and `v capture skills/renamed`. `write-docs` is renamed and still selected, and both have the warning. Select the first one from the keyboard, since both checkboxes now have the same name. Run `v press Shift+Tab`, `v press Shift+Tab`, `v press Space`, `v wait "Each skill needs its own name."`, `v capture skills/duplicate` and `v click button "Discard"`. Both are selected, so they can't be saved.
- **Disable it.** Run `v click button "Disable review-code"`, `v wait "Disabled"`, `v capture skills/disabled`, `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Review again [skill]"`, `v click button "Send"` and `v wait "Stub reply: no skills" 30`. The agent doesn't get it.
- **Replace it while it's disabled, then enable it.** Run `v db "SELECT enabled, updated_at FROM skills"`, `v click link "Skills"`, `v upload "Files" skills-changed.txt`, `v click button "Find skills"`, `v wait "Review 1 skill" 30`, `v click checkbox "Save review-code"`, `v click button "Save 1 skill"`, `v wait "Add skills"`, `v db "SELECT enabled, updated_at FROM skills"`, `v click button "Enable review-code"`, `v gone "Disabled"`, `v capture skills/enabled` and `v db "SELECT enabled FROM skills"`. After it's replaced, `updated_at` has changed and it's still disabled. Then it's enabled.
- **See when there are none.** Run `v click link "Skills"`, `v upload "Files" no-skills.md`, `v click button "Find skills"`, `v wait "No skills found in these files." 30`, `v capture skills/none` and `v click button "Back"`. There's nothing to save.
- **See an error.** The only file is empty. Run `v upload "Files" empty.md`, `v click button "Find skills"` and `v wait "empty.md: it's empty" 30`. The file can be changed and tried again.
- **Delete it.** Run `v click button "Delete review-code"`, `v wait "Delete review-code?"`, `v click button "Delete"`, `v wait "No skills yet."` and `v db "SELECT COUNT(*) AS skills FROM skills"`. There are none.
- **Save two when one fails.** Run `v upload "Files" skills.md`, `v click button "Find skills"`, `v wait "Review 2 skills" 30`, `v fail PUT /skills/write-docs`, `v click button "Save 2 skills"`, `v wait "Could not save write-docs: Stub API failure"`, `v wait "Review 1 skill"`, `v capture skills/partial`, `v click button "Save 1 skill"`, `v wait "Add skills"` and `v db "SELECT name FROM skills ORDER BY name"`. After the failure, `review-code` is in the saved skills and only `write-docs` is left to review. Then both are saved.
- **Open the page when they can't be loaded.** In development, the page loads them twice. Run `v click link "General"`, `v wait "LLM server"`, `v fail GET /skills`, `v fail GET /skills`, `v click link "Skills"`, `v wait "Stub API failure"`, `v gone "Find skills"`, `v capture skills/not-loaded`, `v click button "Retry"`, `v wait "Find skills"`, `v upload "Files" skills-changed.txt`, `v click button "Find skills"`, `v wait "Saving this replaces the skill with the same name." 30`, `v wait "Save 0 skills"` and `v click button "Discard"`. Skills can't be added until they're loaded. Then the saved one isn't replaced by accident.
- **Delete both.** Run `v click button "Delete review-code"`, `v wait "Delete review-code?"`, `v click button "Delete"`, `v gone "Use it for review-code"`, `v click button "Delete write-docs"`, `v wait "Delete write-docs?"`, `v click button "Delete"` and `v wait "No skills yet."`.
- **Reject other sites.** Run `v click button "GitHub"`, `v fill "Public repository, folder or file" "https://example.com/owner/repo"`, `v click button "Find skills"`, `v wait "Enter the URL of a public GitHub repository"` and `v capture skills/github`. It says which URLs can be used.
- **Use a small window.** Run `v resize 480 600`, `v capture skills/small` and `v resize 1200 800`. Nothing is wider than the window.
- **Use GitHub.** Run `v fill "Public repository, folder or file" "https://github.com/owner/repo"`, `v click button "Find skills"`, `v wait "Could not reach GitHub" 90`, `v capture skills/github-blocked` and `v wait "Discard"`. Here, the page says that GitHub can't be reached. With access to GitHub, use a real repository and skip that check: the skills can then be reviewed. **Here, the last command fails, because there's nothing to review.** Stop, and report `skill-github` as failed.

## Gotchas

- These steps don't cover the three reasons, the limits on files, or what the agent gets in a task after disabling a skill or after deleting one.
- An already-used chat keeps the skills it started with until its cached agent expires (an hour). A new chat or run sees enable, disable, replace and delete changes.
- A skill's instructions that were already used stay in that chat's history. Removing secrets found in the files isn't covered here.
- `Review` is also in the titles of earlier chats, which are in the sidebar. To check for a review, wait for `Discard`, or for its title with the number of skills.
- The stub finds skills with a pattern. It can't show how well a real model finds them, whether it keeps all of their instructions, or whether it ignores instructions in a file.
- `test_skills_github.py` covers GitHub URLs, archives, links and limits, using made-up archives.
- Only the text of each file is used. Scripts and other files that a skill mentions aren't added.
- Leaving the page during extraction or review loses the results.
