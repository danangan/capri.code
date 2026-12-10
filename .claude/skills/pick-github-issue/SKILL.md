---
name: pick-github-issue
description: Picks the next GitHub issue to work on from the repository's Todo and claims it. Finishes bigger tasks that are already under way before starting new ones, then goes by priority label, then lowest risk, then oldest first. Skips issues that are blocked, assigned or already have a pull request. Claims the chosen issue by moving it to In progress, mirroring that in its projects, and commenting with the branch it starts. Use whenever the user asks what to work on next, to pick up, grab, take or start an issue or ticket, to work the Todo or the backlog, or "find me something to do", even if they don't say "pick". It only picks and claims, so the work itself and merging it come after.
---

# Pick a GitHub issue

Issues reach Todo through the [triage skill](../triage-github-issues/SKILL.md), which makes each one a user story with acceptance criteria, labels its type, priority (`P0` to `P3`) and risk, and splits big ones into parts that link to each other. This skill takes the next one from Todo and claims it, so no other agent or person starts the same work.

It only picks and claims: it doesn't change the code, push, or open a pull request. Don't assign or unassign anyone, and don't change issues other than the one you claim.

The issue's own status (Todo, In progress, Done, shown in place of Open on its page) is the source of truth. Projects it belongs to only mirror it. `gh issue` can't read or set the status, so use `gh api`.

## 1. Find the statuses

```sh
repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
owner=${repo%/*} name=${repo#*/}
gh api graphql -F owner="$owner" -F name="$name" \
  -f query='query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { planningStatuses(first: 50) { nodes { id name category { key } } } } }' \
  --jq '.data.repository.planningStatuses.nodes'
```

Go by each status's category `key`, since names can be renamed: `planned` is Todo and `started` is In progress. Keep In progress's id for step 5.

If the repository has no statuses with those categories, there's no Todo to pick from: stop and say so. Don't pick from the Backlog, since its issues aren't triaged yet.

## 2. Read Todo

```sh
gh api "repos/$repo/issues?state=open&per_page=100" --paginate \
  --jq '.[] | select(.pull_request | not) | select(.status.category == "planned") | {number, title, created_at, assignees: [.assignees[].login], labels: [.labels[].name], body}'
```

If Todo is empty, stop and say so.

## 3. Drop what can't be picked

Leave out an issue when:

- **It's assigned to someone.** They own it, even if it's still in Todo.
- **An open pull request refers to it.** Someone is already on it:

  ```sh
  gh api graphql -F owner="$owner" -F name="$name" -F number=<n> \
    -f query='query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { issue(number: $number) { timelineItems(itemTypes: [CROSS_REFERENCED_EVENT], first: 50) { nodes { ... on CrossReferencedEvent { source { ... on PullRequest { number state } } } } } } } }' \
    --jq '[.data.repository.issue.timelineItems.nodes[].source | select(.state == "OPEN") | .number]'
  ```
- **It's blocked.** Its body says it depends on, is blocked by, or comes after an issue that's still open, such as `Depends on #41` in its `## Related` section. Look up each one it names: a closed issue doesn't block.
- **It has a `needs-info`, `duplicate`, `invalid` or `stale` label.** Triage left it unfinished.

## 4. Rank the rest

Compare the issues in this order, going to the next rule only to break a tie:

1. **Part of a bigger task that's under way.** Finishing a feature that's mostly shipped is worth more than starting a new one, even a more urgent one: its finished parts aren't much use until the last part lands. An issue is a part when its `## Related` section says `Split from #<original>` and lists the other parts, or when it's a sub-issue of a parent issue (step 4a). The bigger task is under way when at least one other part is closed as completed or is In progress. Among parts of tasks under way, prefer the task with the larger share of its parts done.
2. **Priority:** `P0`, then `P1`, `P2`, `P3`, then no priority label.
3. **Risk:** `risk: low`, then `risk: medium`, `risk: high`, then no risk label. Between equally urgent issues, the safer change ships sooner and is less likely to break something.
4. **Age:** the oldest issue first, by `created_at`.

### 4a. Check the other parts

For an issue split by triage, read the numbers in its `## Related` section and get each part's state:

```sh
gh api "repos/$repo/issues/<part>" --jq '{number, state, state_reason, status: .status.name}'
```

A part is done when its `state` is `closed` and its `state_reason` is `completed`. A part closed as `not_planned` doesn't count either way.

For sub-issues, get the parent and how far along it is:

```sh
gh api graphql -F owner="$owner" -F name="$name" -F number=<n> \
  -f query='query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { issue(number: $number) { parent { number title state subIssuesSummary { total completed } subIssues(first: 50) { nodes { number state stateReason status { name } } } } } } }' \
  --jq '.data.repository.issue.parent'
```

`null` means it has no parent.

## 5. Claim it

Claim the top issue. Another agent may have taken it since step 2, so read its status and assignees again first. If it's no longer in Todo, or has an assignee, go to the next one.

1. **Set it to In progress** with the issue's node id and In progress's status id:

   ```sh
   node=$(gh api "repos/$repo/issues/<n>" --jq .node_id)
   gh api graphql -F issue="$node" -F status=<in progress id> \
     -f query='mutation($issue: ID!, $status: ID!) { setIssueStatus(input: {issueId: $issue, statusId: $status}) { issue { number status { name } } } }' \
     --jq '.data.setIssueStatus.issue'
   ```

   The result shows the new status: check it's In progress.
2. **Mirror it in its projects**, as in step 13 of the [triage skill](../triage-github-issues/SKILL.md#13-sync-the-projects): for each project the issue is already in, set the item's Status to the option that matches In progress (`In progress`, `In Progress`, `Doing` or `Started`). Never add the issue to a project.
3. **Start the branch** from the latest main, named `<type>/<n>-<short-slug>`, such as `fix/72-rate-limit-options`, with the type from its label (`bug` becomes `fix`, others keep their name: `feature`, `docs`, `chore`):

   ```sh
   git fetch origin
   git switch -c <branch> origin/main
   ```

   If there are uncommitted changes, don't switch: stop and report, since they belong to other work.
4. **Comment** so people and other agents can see it's taken:

   ```sh
   gh issue comment <n> -R "$repo" --body "Started working on this on branch \`<branch>\`."
   ```

## 6. Report

Tell the user:

- **The issue picked:** number, title and URL.
- **Why it came first:** the rule from step 4 that decided it, such as "the last open part of #40, whose other 2 parts are done", "the only low-risk P1" or "the oldest low-risk P1".
- **The plan:** its acceptance criteria, as the checklist the work has to meet, and the branch.
- **What was skipped,** with the reason for each: assigned, open pull request, blocked by #n, or a triage label.
- **Anything you couldn't do,** such as project items you couldn't update because the token lacks the `project` scope.

If nothing could be picked, say why: Todo is empty, or every issue in it was skipped.
