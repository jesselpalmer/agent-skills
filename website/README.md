# codepail.dev

The Codepail website. It is a static [Astro](https://astro.build) site generated from this repository, so a skill's page changes when the skill does.

## Run it locally

Use Node.js 22.23.4 or later. CI uses the version in `.nvmrc`, 26, and so does Vercel, which picks the newest version `engines.node` in `package.json` allows.

```sh
cd website
npm ci
npm run dev
```

Open http://localhost:4321. The dev server reloads when anything in `skills/`, `README.md`, `install.py` or `tests/` changes.

| Command | What it does |
| --- | --- |
| `npm run build` | Builds the site into `dist/`. Fails if the catalog disagrees with the skills (see below). |
| `npm run serve` | Serves `dist/` the way Vercel will: clean URLs, redirects, headers and the production Content-Security-Policy. |
| `npm run check` | Type-checks the site. |
| `npm test` | Unit and consistency tests (Vitest). |
| `npm run check:links` | Checks every internal link, fragment, repository file link, canonical URL and sitemap entry in `dist/`, offline. |
| `npm run test:e2e` | Browser tests (Playwright) against `npm run serve`: axe on every page, console and CSP errors, copy buttons, keyboard use, pages without JavaScript and 320px screens. |
| `npm run screenshots` | Saves full-page screenshots at desktop, tablet and mobile widths to `screenshots/`. |
| `npm run lighthouse` | Lighthouse on the main pages; fails below 95 in any category. Reports go to `.lighthouseci/`. |
| `npm run check:external` | Checks links to other websites. Needs the network. |
| `npm run verify` | Type check, tests, build, link check and browser tests, in that order. |

The first time you run the browser tests, install Playwright's Chromium with `npx playwright install chromium`. To use a Chromium you already have, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` for the browser tests and `CHROME_PATH` for Lighthouse.

## Where the content comes from

The site keeps no copy of anything the repository already says.

| On the site | Source |
| --- | --- |
| Skill names, titles, descriptions, when not to use a skill, workflow version and the full instructions | `skills/<name>/SKILL.md` |
| Codex's display name, short description and default prompt | `skills/<name>/agents/openai.yaml` |
| Which other skills a skill installs, and in what order | `REQUIRES` in `install.py` |
| Example requests, how to run a skill in each agent, install and uninstall steps, compatibility checks | `README.md` |
| The written test cases on each skill page | `tests/<name>.md`, or `tests/workflows.md` |
| How the catalog groups skills, what a plain run does, what each skill can change and when | `src/data/skills.yaml` |

`src/data/skills.yaml` holds the facts the skill files don't state in one place. Every quote, example prompt and verbatim phrase in it names its source file, and each build and test run checks that the file still contains it. When a skill's wording changes, the build stops and names the entry to update. Set `CODEPAIL_ALLOW_STALE=1` to build anyway while you fix it; the dev server only warns.

Pages quote README sections by heading and paragraphs by their first words, so renaming a quoted heading or rewording a quoted paragraph also stops the build with the text it was looking for.

### Adding or changing a skill

1. Add the skill folder and its `REQUIRES` entry in `install.py`, and add it to the README's skill table, as the repository tests already require.
2. Add an entry for it in `src/data/skills.yaml`, with its job, reach level and quotes from its `SKILL.md`.
3. Run `npm test` and `npm run build`. A missing entry, a quote that isn't in the file, or a README row that disagrees with the installer fails with a message naming it.

The skill gets its page, catalog entry, sitemap entry and links automatically.

## Deploying

Vercel builds the site from the `website` folder.

- Create a Vercel project from this repository with **Root Directory** set to `website`, and keep **Include files outside the root directory in the Build Step** on, because the build reads `../skills`, `../README.md` and the rest of the repository.
- `vercel.json` sets the build, clean URLs, security headers, long caching for hashed assets, and permanent redirects from `www.codepail.dev`, `codepail.com` and `www.codepail.com` to `https://codepail.dev`. The redirects take effect only once those domains are added to the project.
- The Content-Security-Policy applies only on `codepail.dev`, so preview deployments keep the Vercel toolbar. `npm run serve` applies it, so the browser tests and Lighthouse check it.
- `ignoreCommand` skips a deployment when nothing the site is built from changed since the last one.

The site has no server code, database, analytics or cookies.
