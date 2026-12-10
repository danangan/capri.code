# Usage

A user sees how many tokens their task runs and chat replies used, in total and per day over the last 7, 14 or 30 days.

## Sub-features

- `usage-empty` shows 0 tokens and a day for each day of the range before anything has run.
- `usage-total` counts the tokens of each chat reply and task run.
- `usage-range` switches between 7, 14 and 30 days, with the chosen one pressed.

## How to get to it (user POV)

- Choose `Usage` in the menu.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).

Steps:

- **See it empty.** Run `v click link "Usage"`, `v wait "Total tokens used" 15`, `v snapshot` and `v capture usage/empty`. The total is `0`, `7 days` is pressed in the `Range` group, and the `Tokens per day` chart has 7 days, each 0.
- **Use some tokens.** Run `v click link "New chat"`, `v fill "Message" "Count my tokens"`, `v press Enter` and `v wait "Stub reply: ok" 30`.
- **See the total.** Run `v click link "Usage"`, `v wait "Total tokens used"`, `v snapshot`, `v capture usage/used` and `v api GET "/usage?days=7"`. The total is more than 0, and today's day in the API has input and output tokens.
- **Change the range.** Run `v click button "14 days"`, `v wait "Per day"`, `v snapshot` and `v capture usage/14-days`. `14 days` is pressed, and the chart has 14 days.

## Gotchas

- The stub counts a prompt's tokens from its length, so check that the total is above 0, not an exact number.
- Days are in UTC, so today in the chart can be a day before or after the local date.
- The page refreshes every 30 seconds. Open it again to see a new total sooner.
