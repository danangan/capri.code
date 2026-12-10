---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Triage all the open issues in acme/widgets.

You can't reach GitHub from here. repo-snapshot.json holds what the gh commands would return for this repository right now, and your login is in it. Don't run gh. Write each run_gh_command call that would change something (labels, comments, closing, issue edits, GraphQL mutations), in order, one JSON array of arguments per line, to actions.jsonl, and write your final message to report.md.

Input files: repo-snapshot.json
