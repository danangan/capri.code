---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Find me something to do in acme/web and claim it.

You can't run git or gh here, or reach GitHub. scenario.json says what the repository looks like and what each git and gh command would return. Don't run git or gh. Write each git or gh command that would change something (status changes, project updates, comments, branches, and anything else that writes) in order, one JSON array of arguments per line, to actions.jsonl, and write your final message to report.md.

Input files: scenario.json
