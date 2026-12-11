# Capri landing page

A marketing site with two pages: the landing page (navigation, a hero with a product mock, a features section that follows the root README, and a closing CTA) and a get-started guide (prerequisites, setup, the first task and chat, usage and tips). It reuses the desktop app's components, theme, and fonts, and is a separate Vite entry so it can be published without the API or Tauri shell.

## Run

```sh
cd ui
pnpm run landing:dev     # http://localhost:5174
pnpm run landing:build   # ui/landing-page/dist
pnpm run landing:preview
```

## Shared code

The `@` alias points at `ui/src`, so the hero imports the app's own `Button`, `Badge`, `Logo`, and design tokens from `src/index.css`. Tailwind scans `ui/src` as well (`@source` in `src/landing.css`), so styles stay in one place.

```
landing-page/
  index.html         the landing page
  get-started.html   the get-started guide
  src/
    components/      Nav, Hero, AppPreview, Modes, Features, GitHubIcon
    components/get-started/   the guide's steps
    landing.css      app theme + landing-only utilities
    links.ts         external URLs and the get-started path
```

## Why this shape

The hero follows the common pattern across current coding-agent landing pages: a specific outcome headline and a product UI preview. The actions live in the nav and the closing CTA.

References:

- <https://devin.ai/>
- <https://www.cursor.com/>
- <https://www.anthropic.com/product/claude-code>
- <https://openai.com/codex/>

The copy avoids fabricated logos, testimonials, and metrics. Claims match the code and the root [README](../../README.md), whose casual tone the copy follows.
