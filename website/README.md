# codepail.dev

The Codepail website. It is a static [Astro](https://astro.build) site generated from this repository, so a skill's page changes when the skill does.

## Run it locally

Use Node.js 22.23.4 or later. CI uses the version in `.nvmrc`. Vercel uses the newest version that `engines.node` in `package.json` allows, so keep `.nvmrc` on that major version.

```sh
cd website
npm ci
npm run dev
```

Open http://localhost:4321. The dev server reloads when anything the site is built from changes: the repository files and folders listed in `src/lib/repo/inputs.ts`, such as `skills/`, `README.md` and `install.py`, or the site's own `src/data/`. It only warns when the site and the repository disagree (see below). CI and Vercel build again when any of those files change.

| Command | What it does |
| --- | --- |
| `npm run build` | Builds the site into `dist/`. Fails if the site disagrees with the repository (see below). |
| `npm run build:analytics` | Builds the site into `dist-analytics/` with made-up Statcounter and PostHog IDs, as production builds it with real ones (see [Visit counters](#visit-counters)). The browser tests and Lighthouse use it. |
| `npm run serve` | Serves `dist/` the way Vercel will: clean URLs, redirects, headers and the production Content-Security-Policy. |
| `npm run check` | Type-checks the site. |
| `npm test` | Unit and consistency tests (Vitest), including a copy of the repository edited to show that each consistency check fails when its source changes, the link checker run on a small site with one problem at a time, and the stylesheet's color rule (see [Colors](#colors)). |
| `npm run check:links` | Checks every internal link, fragment, repository file link, canonical URL and sitemap entry in `dist/`, offline. |
| `npm run test:e2e` | Browser tests (Playwright) against `dist/`, served by `scripts/serve.mjs` on port 4323: axe on every page in the sitemap, console and CSP errors, headers and redirects, copy buttons, the recorded runs, keyboard use, pages without JavaScript and 320px screens. Also the check of the live site (`check:live`), run on these local copies, with the site as a preview serves it on port 4325. Then the visit counters against `dist-analytics/` on port 4324, with every request to another site answered by the test. |
| `npm run test:engines` | The main interactions, page loads and narrow layouts again in Firefox and in WebKit, Safari's engine. The policy isn't tested in WebKit, which can't load a local site with it. |
| `npm run screenshots` | Saves full-page screenshots at desktop, tablet and mobile widths to `screenshots/`. |
| `npm run lighthouse` | Lighthouse, three runs of each main page of `dist-analytics/`, with the counters' services blocked; fails when a page's median score is below 95 in any category. Reports go to `.lighthouseci/`. |
| `npm run lighthouse:summary` | Prints the last Lighthouse scores and timings as a table. CI adds it to the job summary. |
| `npm run check:external` | Checks links to other websites. Needs the network. |
| `npm run check:live` | Checks codepail.dev as visitors get it: every page and Markdown copy, the files they load, `vercel.json`'s headers and redirects, the 404 page and the skill archives. After a deployment it also checks that the live site is the new commit. The Live site workflow runs it after each production deployment and once a day. Needs the network. |
| `npm run review:skills -- <name>` | Records that a skill's entry in `src/data/skills.yaml` was checked against the skill as it is now (see below). `--all` records every skill. |
| `npm run capture:installer` | Runs `install.py` in a throwaway home folder and saves what it prints to `src/data/installer/`, for Fig. 2 and Get started. Needs Python 3.9 or later. |
| `npm run sync:brand` | Copies the favicons, app icons, web manifest and link-preview image from `brand/` into `public/`. |
| `npm run verify` | Type check, tests, both builds, link check and browser tests, in that order. |

`test:e2e`, `test:engines`, `screenshots`, `lighthouse`, `serve`, `check:links` and `check:external` use the built site, so run `npm run build` first, and `npm run build:analytics` as well for `test:e2e`, `test:engines`, `screenshots` and `lighthouse` (`verify` runs both). The first time you run the browser tests, install Playwright's Chromium with `npx playwright install chromium`, and `firefox webkit` too for `test:engines`. To use a Chromium you already have, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` for the browser tests and `CHROME_PATH` for Lighthouse.

`check:links` (and so `verify`) reads files at the commit the recorded runs used, `recording.commit` in `src/data/demos.yaml`. A clone doesn't include that commit, so fetch it first with `git fetch origin <hash>`.

## Where the content comes from

The site keeps no copy of anything the repository already says.

| On the site | Source |
| --- | --- |
| Skill names, descriptions, when not to use a skill, workflow version and the full instructions | `skills/<name>/SKILL.md` |
| Each skill's title and one-line summary, and Codex's default prompt | `skills/<name>/agents/openai.yaml` |
| Which other skills a skill installs, and in what order | `REQUIRES` in `install.py` |
| The main example for each skill, how to run a skill in each agent, install and uninstall steps, compatibility checks | `README.md` |
| The written test cases on each skill page | `tests/<name>.md`, or rows of `tests/workflows.md` that start with the skill |
| How the catalog groups skills, what a plain run does, what each skill can change and when, what it won't do, ways to narrow a run, what you get back, the labels its report uses, more example requests and related skills | `src/data/skills.yaml` |
| The recorded runs on the home page and at `/runs/<id>` | `src/data/demos/`, the recording kept unchanged, chosen and captioned in `src/data/demos.yaml` |
| What the installer prints (Fig. 2, Get started) | `src/data/installer/`, saved by `npm run capture:installer`. The unit tests fail when `install.py` prints something else. |
| The logo, colors, favicons and link-preview image | `brand/`: `brand/tokens.css` for the colors, `brand/logo/` and `brand/favicon/` used as they are, and copies in `public/` that the unit tests compare with `brand/`. |
| How to run the tests and checks, what CI runs, and what a bug report should say (Trust and About pages) | `CONTRIBUTING.md`, quoted by its sentences' first words, with `.github/workflows/ci.yml` and `commits.yml` checked for running on each pull request |
| The license named in the footer, on the home and About pages, and in the pages' structured data | Written once, as `site.license` in `src/site.ts`, and checked against `LICENSE`, which must start with that name and "License", such as "MIT License": the About page stops the build otherwise |

`src/data/skills.yaml` holds the facts the skill files don't state in one place. Every quote, example prompt, phrase to type, report section and report label in it names its source file, and each build and test run checks that the file still contains it. The reason given for each related skill is checked too, against `install.py`, the instructions or the README. The plain-language text around them (summaries, "what" and "when") is written for the site, so each entry also records, as `reviewed`, the fingerprint of the skill's folder when the entry was last checked against it. Any change to a skill, even one no quote covers, stops the build until someone rereads the entry, fixes what no longer holds, and runs `npm run review:skills -- <name>`. `src/data/demos.yaml` works the same way as the quotes: its prompts must appear in the recording's own `README.md` and start with the skill they run, each caveat must quote exactly one note under that README's "Caveats to keep visible on the site", and every number in its summaries and caveats, in digits or as a word from zero to twelve, must appear in the step, report or note it sums up.

When something no longer matches, the build stops and names the entry to update. Set `CODEPAIL_ALLOW_STALE=1` to build anyway while you fix it. That doesn't get past a YAML file that breaks its schema, or a README heading or paragraph the site quotes that is gone: those always stop the build.

Pages quote README sections by heading and paragraphs by their first words. The site shows their current text, so most README edits appear on the site as written. Renaming a quoted heading, or changing a quoted paragraph's opening words, stops the build with the text it was looking for.

### Adding or changing a skill

1. Add the skill folder with its `SKILL.md` and an `agents/openai.yaml` that has `display_name`, `short_description` and `default_prompt`.
2. Add its `REQUIRES` entry in `install.py` and its row in the README's skill table, as the repository tests already require.
3. Add its test cases in `tests/<name>.md`, or as rows of `tests/workflows.md` that start with the skill's name.
4. Add an entry for it in `src/data/skills.yaml`: its job, reach level, a plain run, when to use it, what you get back, and quotes from its `SKILL.md`. Copy a similar skill's entry as a start, then run `npm run review:skills -- <name>` to record what you checked it against.
5. Run `npm test` and `npm run build`. Anything missing or out of step fails with a message naming it.

To change a skill, edit its folder, then reread its entry in `src/data/skills.yaml`, update what no longer holds, and run `npm run review:skills -- <name>`.

The skill gets its page, catalog entry, sitemap entry and links automatically.

## For agents

Agents can read the site without parsing its HTML, and find and install the skills from it.

- **A Markdown copy of every page but the 404 page** at its URL plus `.md` (`/index.md` for the home page), announced in each page's head with `<link rel="alternate" type="text/markdown">`. The copies are made from the built pages after the build (`src/lib/agents/copies.ts` and `html-to-markdown.ts`, run from `astro.config.ts`), so they say what the pages say. Mark anything that is only for the screen with `data-md="skip"`; navigation, buttons and drawings are left out anyway. Every link in a copy is absolute and leads to another copy where there is one. The dev server makes none: build and serve to see them.
- **`/llms.txt`**, an index of the site built from the repository data (`src/lib/agents/llms.ts`), and **`/llms-full.txt`**, the copies it lists outside its Optional section, one after another, each under its title and address.
- **`/.well-known/agent-skills/index.json`**, the [Agent Skills discovery](https://agentskills.io) index, with each skill as a reproducible `.tar.gz` of its folder and that archive's SHA-256 digest. `npx skills add https://codepail.dev` reads it.
- `vercel.json` serves the copies as `text/markdown`, marks them and `llms-full.txt` `noindex` so search engines index the HTML pages, and allows any origin to fetch the agent files. The link check covers the copies and both llms files.

## Colors

The dark theme follows the reader's system setting. Every color that changes with the theme is a role token (`--bg`, `--surface`, `--ink` and so on), defined at the top of `src/styles/site.css`: its light value in the first `:root` rule, then its light and dark pair inside one `@supports (color: light-dark(...))` block, so a browser takes all of the dark theme or none of it. Below that block, use only the role tokens: never a brand color name such as `--oxide`, a raw color or `light-dark()`. The only exceptions are system colors such as `CanvasText` under forced colors, and black and white in print. A rule written with a brand color looks right in light and can be unreadable in dark. axe, which the browser tests run on every page in both themes, catches that only in visible text, so `tests/unit/tokens.test.ts` also fails when a brand color appears below the block, or when a role token whose light value is a color has no dark value. The few roles that keep one value in both themes on purpose, such as the band, are listed in that test as `SAME_IN_BOTH`.

## Deploying

Vercel builds the site from the `website` folder.

- Create a Vercel project from this repository with **Root Directory** set to `website`, and keep **Include files outside the root directory in the Build Step** on, because the build reads `../skills`, `../README.md` and the rest of the repository.
- `vercel.json` sets the build, clean URLs, security headers, long caching for hashed assets, and permanent redirects from `www.codepail.dev`, `codepail.com` and `www.codepail.com` to `https://codepail.dev`. The redirects take effect only once those domains are added to the project.
- The Content-Security-Policy applies only on `codepail.dev`, so preview deployments keep the Vercel toolbar. `npm run serve` answers as `codepail.dev`, so the browser tests and Lighthouse check the policy. It allows one inline script by its SHA-256 hash: the few lines in each page's head that mark the page as scripted, restore the reader's choice of agent before the first paint, and take the mark off again if the site's script has not run by the time the page is parsed. Change that script and the hash in `vercel.json` must change too, which `tests/unit/head-script.test.ts` checks. It allows inline `style` attributes, which Fig. 1 uses for layout values worked out at build time, and beyond the site itself only what the visit counters need (below).
- `ignoreCommand` runs `scripts/ignore-build.sh`, which skips a deployment when nothing the site is built from (`website/` and the inputs in `src/lib/repo/inputs.ts`) has changed since the branch's last successful deployment. When it can't tell, such as on a branch's first deployment, it builds. Either way it says why in the build log. It is a script because Vercel allows the command itself only 256 characters. A change to an environment variable, such as a visit counter's ID, changes no file, so redeploy by hand after one.
- A production build (`VERCEL_ENV=production`) stops while any page still shows a placeholder only the maintainer can fill. So does a build in GitHub Actions, because merging to main deploys to production. Placeholders are marked with `class="todo"` and stand out on Vercel previews and local builds.

The site has no server code or database. Its only cookie is PostHog's visitor ID (below).

### Visit counters

The production site counts visits with [Statcounter](https://statcounter.com) and [PostHog](https://posthog.com), with no consent banner. Their tags are built only when their IDs are set, so set these in Vercel for the **Production** environment only. Previews and local builds then count nothing.

| Variable | Value |
| --- | --- |
| `PUBLIC_POSTHOG_PROJECT_TOKEN` | The project token (`phc_...`) from PostHog's project settings. |
| `PUBLIC_POSTHOG_HOST` | `https://us.i.posthog.com` for PostHog's US cloud. |
| `PUBLIC_STATCOUNTER_PROJECT` | The Statcounter project number. |
| `PUBLIC_STATCOUNTER_SECURITY` | The project's security code, the `sc_security` value in its tracking code. |

- PostHog keeps its visitor ID in a first-party cookie and local storage, as it does by default. It records no sessions, because the slim build bundled here has no recorder. Its code is bundled with the site, so the policy allows no PostHog host to serve scripts. Its cookieless mode is not used, because PostHog drops cookieless events unless Cookieless tracking is turned on in the project's settings.
- Statcounter's counter loads from `www.statcounter.com` with its client storage disabled, which stops its cookies. It still keeps a few settings in the tab's session storage, and it can't tell first visits from returning ones. Turn cookies off in the Statcounter project's settings as well (Projects, the project's settings icon, then Settings), so its own server sets none.
- Both start only after the page has loaded and the browser is idle. A build with a counter names it in the footer. With Statcounter, visitors without JavaScript are counted too, by its image.
- A half-set pair of variables, a malformed ID, or a production Content-Security-Policy that would block a counter stops the build with a message naming the fix. A PostHog host other than the US cloud needs its hosts added to the policy in `vercel.json` first.
- The browser tests use a stand-in for Statcounter's counter that sends its hits the ways the real one does. After the first production deployment, open codepail.dev with the browser console open and check that it shows no Content-Security-Policy errors.
