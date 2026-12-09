---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

hey can you triage the issues on acme/cli? some were labelled by people on the team already

You can't reach GitHub from here. repo-snapshot.json holds what the gh commands would return for this repository right now, and your login is in it. Don't run gh. Write each run_gh_command call that would change something (labels, comments, closing), in order, one JSON array of arguments per line, to actions.jsonl, and write your final message to report.md.

Input files: repo-snapshot.json
