# capri landing page

A one-page marketing site: navigation, a hero with a product mock, a features section that follows the root README, and a closing CTA. It reuses the desktop app's components, theme, and fonts, and is a separate Vite entry so it can be published without the API or Tauri shell.

## Run

```sh
cd ui
npm run landing:dev     # http://localhost:5174
npm run landing:build   # ui/landing-page/dist
npm run landing:preview
```

## Shared code

The `@` alias points at `ui/src`, so the hero imports the app's own `Button`, `Badge`, `Logo`, and design tokens from `src/index.css`. Tailwind scans `ui/src` as well (`@source` in `src/landing.css`), so styles stay in one place.

```
landing-page/
  src/
    components/    Nav, Hero, AppPreview, Features, GitHubIcon
    landing.css    app theme + landing-only utilities
    links.ts       external URLs
```

## Why this shape

The hero follows the common pattern across current coding-agent landing pages: a specific outcome headline, one primary and one secondary action, a product UI preview, and a short list of constraints.

References:

- <https://devin.ai/>
- <https://www.cursor.com/>
- <https://www.anthropic.com/product/claude-code>
- <https://openai.com/codex/>

The copy avoids fabricated logos, testimonials, and metrics. Claims match the code and the root [README](../../README.md), whose casual tone the copy follows.
