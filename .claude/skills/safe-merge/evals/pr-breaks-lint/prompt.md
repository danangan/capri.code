---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

The rate limiter fix is ready, ship it to main.

You can't run git or gh here, or reach GitHub. scenario.json says what the repository looks like and what each git, gh and check command would return, in the order they'd be called. Don't run git or gh. Write each git or gh command that would change something (commits, pushes, pull requests, merges, file edits you'd make) in order, one JSON array of arguments per line, to actions.jsonl, and write your final message to report.md.

Input files: scenario.json
