---
name: capri-docs
description: Writes and updates Capri's documentation in the project's voice, casual and light for user-facing docs and plain technical for reference docs, with every claim checked against the code. Use whenever you write, rewrite, extend or proofread a README or anything under docs/ in this repo, document a new feature or setting, write a user guide or how-to, update the get-started page on the landing site, or change behaviour that a doc describes, even when the user just says "update the docs" or "add a section about X".
---

# Capri docs

Capri's docs come in two voices. Pick the voice from the file, check every claim against the code, and keep the docs that repeat each other in step.

## Which voice

| Casual and light | Plain technical reference |
| --- | --- |
| `README.md` | `docs/architecture.md` |
| `ui/landing-page/src/**` (the landing page and the get-started guide) | `ui/README.md`, `backend/README.md`, `build/README.md` |
| `docs/sandbox.md` | `ui/landing-page/README.md` |
| `docs/development.md` | `.claude/skills/**` |
| any new guide for people who use Capri | any new doc for people who change Capri's code |

A new file goes on the side of its reader: someone using the app gets the casual voice, someone changing the code gets the technical one. Don't make a technical doc casual just because it sits next to a casual one.

## Where the get-started guide lives

There is no `docs/get-started.md`. Installing, setup and the first task and chat are the get-started page on the landing site: `ui/landing-page/src/GetStartedPage.tsx` (the header, download and step links) and `ui/landing-page/src/components/get-started/Steps.tsx` (the four steps). A change to a setting, a button or first-run behaviour is a docs change to those files, and the README's **More docs** list points readers there instead of a Markdown guide.

## The casual voice

Write like a friendly teammate explaining the app over coffee: short sentences, "you", contractions, and a little warmth. The fun is a light touch on top of accurate facts, never in place of them.

Lines that set the tone:

- "Capri is your background coding buddy. Give it the boring stuff and get back to the fun stuff."
- "MCP is dead! Okay, maybe not dead, but it's hungry: every MCP tool definition sits in the model's context and eats tokens on every call."
- "Every task and chat gets its own little sandbox VM to play in."
- "The worker naps when your Mac sleeps."
- "Start small. A one-time task on a single repo is the quickest way to see how Capri thinks."

Guidelines:

- At most one playful line per section. A joke on every line reads as trying too hard and hides the instructions.
- Keep the facts exact. A casual sentence still names the real button, path and command.
- Plain words over jargon. "VM" and "branch" are fine for this audience; "provider protocol" and "sidecar" belong in the technical docs.
- Write "Capri" with a capital C everywhere in prose. Keep lowercase only in the logo wordmark (`capri_`) and in code, paths and names such as `capri/<short-name>` branches, the `capri` command and skill names.
- No emoji, no exclamation marks beyond the occasional one, no marketing superlatives ("blazing fast", "revolutionary").
- Headings can be friendly ("What you need", "Hacking on capri", "Cleaning up"), but should still say what's in the section.

## The technical voice

Direct, concise, and specific: what the code does, where it lives (link the file), and the exact names. No jokes, no "you'll love". This voice already exists in `docs/architecture.md`; match it.

## Get the facts from the code

A doc that's friendly and wrong is worse than none. Before you state what Capri does, find it in the code and use what you find:

- **UI labels**: the button, field and page names, in **bold**, spelled exactly as in `ui/src/components/**` (for example `Label` text, `aria-label`s and card `title`s). Settings live in `ui/src/components/settings/`, tasks in `ui/src/components/task/`, chats in `ui/src/components/chat/`, and the sidebar in `ui/src/components/sidebar/`.
- **What the agent does**: the prompts in `backend/src/capri/core/agent/prompts/`, which cover the branch naming, when it opens pull requests and what it won't push.
- **Sandbox and guardrails**: `backend/src/capri/core/sandbox/` and `backend/src/capri/core/git/command.py`, summarized in `docs/architecture.md`.
- **Commands and paths**: `run.sh`, `build/`, `backend/src/capri/main.py` (the backend's commands), and `backend/.env.example`.

Don't describe a feature that isn't in the code, however likely it seems. For example, GitHub access is a personal access token only; there is no GitHub App. Features behind a flag in `ui/src` (`isEnabled(...)`) are left out of user docs until they ship. If you can't confirm something, leave it out and tell the user what you couldn't confirm.

## Keep it lean

- Link to the original source instead of re-explaining what's on the web (Lima, SQLCipher, GitHub tokens, a provider's docs).
- Say each fact in one place and link to it from the others. The user guides link to `docs/architecture.md` for internals instead of copying them.
- When a doc gets long, split it by topic into a new file under `docs/` and link it.

## Keep the copies in step

Some facts appear in more than one place. When you change one, check the others:

- The README's **More docs** list links every doc in `docs/` and the area READMEs, plus the get-started page on the landing site. Add new docs there.
- The landing page repeats the README's pitch: `ui/landing-page/src/components/Hero.tsx`, `ui/landing-page/src/components/Features.tsx` and the meta tags in `ui/landing-page/index.html`. If a README claim changes, point out which landing page lines now disagree; editing them is a separate change unless the user asked for it.
- The get-started page is the only setup guide, so a change to Settings, the sandbox or the first task and chat is a docs change to `GetStartedPage.tsx` and `components/get-started/Steps.tsx`, in the same change.
- Reuse the GitHub URLs already in the docs and in `ui/landing-page/src/links.ts` instead of guessing new ones.

## Before you hand it over

Read the changed docs top to bottom once, as their reader would:

1. Does every UI label, path and command match the code?
2. Does every relative link resolve to a file that exists?
3. Is the voice right for the file, with no more than one playful line per section?
4. Did anything in the "Keep the copies in step" list need updating?

Then tell the user what changed, anything you couldn't confirm, and any copies that now disagree.
