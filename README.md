<h1 align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/logo/codepail-logo-stacked-dark.svg"><img src="brand/logo/codepail-logo-stacked.svg" alt="Codepail" width="191"></picture></h1>

<p align="center">
  <em>A toolbox of agent skills for software engineers.</em>
</p>

<p align="center">
  <a href="https://github.com/jesselpalmer/codepail/actions/workflows/ci.yml?query=branch%3Amain"><img src="https://img.shields.io/github/actions/workflow/status/jesselpalmer/codepail/ci.yml?branch=main&label=CI" alt="CI status"></a>
  <a href="skills"><img src="https://img.shields.io/badge/skills-17-6B2B20" alt="17 skills"></a>
  <a href="https://agentskills.io/specification"><img src="https://img.shields.io/badge/format-Agent%20Skills-6B2B20" alt="Agent Skills format"></a>
  <a href="https://www.conventionalcommits.org/en/v1.0.0/"><img src="https://img.shields.io/badge/commits-Conventional-6B2B20" alt="Conventional Commits"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/jesselpalmer/codepail?color=6B2B20" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="#install">Install</a>
  ·
  <a href="#compatibility">Compatibility</a>
  ·
  <a href="https://github.com/jesselpalmer/codepail/issues/new/choose">Report an issue</a>
  ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

Codepail's skills help you plan, deliver, review, test, and clean up software work. Use one skill on its own or combine several into a full development workflow. Codepail is created and maintained by [Jesse Palmer](https://github.com/jesselpalmer).

The skills use the open [Agent Skills](https://agentskills.io/specification) format, so any coding agent that reads `SKILL.md` skills can use them, including Claude Code, Codex, Gemini CLI, Antigravity, GitHub Copilot, and Grok Build (formerly Cursor). See [Compatibility](#compatibility) for which agents have been checked.

Choose the skill that matches your goal. Each one works directly in a chat with your agent. The installer includes the other skills it needs, and the plugins install every skill.

| Start with | Example | Also installs |
| --- | --- | --- |
| [`start-task`](skills/start-task/SKILL.md) | `start-task Prepare a branch and worktree for the editor fix.` | Nothing |
| [`do-the-things`](skills/do-the-things/SKILL.md) | `do-the-things Move us toward the MVP. Start at most three items.` | `reconcile`, `triage`, `coordinate`, `deliver`, `panel`, `prune`, `wrap`, `backlog`, `design`, `coverage`, `ci` |
| [`backlog`](skills/backlog/SKILL.md) | `backlog Turn the beta checklist into proposed issues and a launch tracker.` | `reconcile` |
| [`triage`](skills/triage/SKILL.md) | `triage Pick the next three issues for the MVP.` | Nothing |
| [`reconcile`](skills/reconcile/SKILL.md) | `reconcile Compare the roadmap and open issues with main.` | Nothing |
| [`design`](skills/design/SKILL.md) | `design Propose a simpler checkout and review it before implementation.` | `panel` |
| [`ready`](skills/ready/SKILL.md) | `ready Is onboarding ready for a public beta?` | Nothing |
| [`panel`](skills/panel/SKILL.md) | `panel Review this design for usability, accessibility, and implementation risk.` | Nothing |
| [`deliver`](skills/deliver/SKILL.md) | `deliver Fix issue #42 and leave the PR open.` | `panel`, `prune` |
| [`coordinate`](skills/coordinate/SKILL.md) | `coordinate Finish onboarding locally, up to two changes.` | `panel`, `prune`, `deliver` |
| [`coverage`](skills/coverage/SKILL.md) | `coverage Find gaps in checkout retries and add regression tests.` | `triage`, `panel`, `prune`, `deliver`, `coordinate`, `ci`, `wrap` |
| [`ci`](skills/ci/SKILL.md) | `ci Diagnose the failures on PR #42.` | `panel`, `prune`, `deliver`, `coordinate` |
| [`deps`](skills/deps/SKILL.md) | `deps audit only` | `panel`, `prune`, `deliver`, `coordinate` |
| [`release`](skills/release/SKILL.md) | `release Plan the next release and draft the notes.` | `panel`, `prune`, `deliver` |
| [`retro`](skills/retro/SKILL.md) | `retro` | Nothing |
| [`wrap`](skills/wrap/SKILL.md) | `wrap Summarize this session and tell me where to resume.` | `prune` |
| [`prune`](skills/prune/SKILL.md) | `prune Show which branches and worktrees I can remove.` | Nothing |

Examples in this README name the skill first, such as `deliver Fix issue #42`. Type it with your agent's prefix:

| Agent | How to run a skill |
| --- | --- |
| Claude Code, GitHub Copilot, Antigravity, Grok Build | `/deliver Fix issue #42.` |
| Codex | `$deliver Fix issue #42.` |
| Gemini CLI | Ask by name: `Use the deliver skill to fix issue #42.` |

Every agent can also choose a skill on its own when your request matches the skill's description.

> **Full delivery can push branches, open and merge PRs, and clean up merged work.** This applies to explicit implementation runs of `deliver`, `coordinate`, `deps`, and `do-the-things`, including bare `deps` and bare `do-the-things`. Add `local only` to keep changes local or `leave PRs open` to stop before merging. Standalone `panel` and `deps audit only` are read-only.

## Install

You don't need Python to install Codepail. Most agents can install it from this repository with their own commands. Pick the row for your agent. Each way can install all 17 skills, and all but the plugins can also install only the ones you name.

| Agent | Install with | Checked |
| --- | --- | --- |
| Claude Code | [Its plugin commands](#install-as-a-claude-code-plugin) | Installed; a skill ran from the plugin loaded locally |
| Claude chats, Cowork and cloud sessions | [The plugin on your claude.ai account](#claude-apps-and-cloud-sessions) | All 17 skills listed in a cloud session; running one there not yet checked |
| Codex, GitHub Copilot CLI | [Their plugin commands](#install-as-a-codex-or-copilot-plugin) | Installed; running a skill not yet checked |
| Gemini CLI | [`gemini skills install`](#install-with-gemini-cli) | Installed; running a skill not yet checked |
| Antigravity, Grok Build, OpenCode and other agents | [The skills CLI](#install-with-the-skills-cli) or `npx codepail`, which need Node.js | Installed; not yet checked in these agents |
| Most agents, with the GitHub CLI | [`gh skill install`](#install-with-the-github-cli) | Not yet checked |
| Any agent on macOS or Linux | [The installer script](#install-with-the-installer-script), which needs Python | Installed, and a skill ran in three agents (see [Compatibility](#compatibility)) |

Codepail isn't listed in any marketplace or directory yet, such as Anthropic's plugin directory, skills.sh, or the Antigravity and Grok Build marketplaces, so you can't find it by searching in your agent. Listings are planned for the first release. Until then, the commands below install straight from this repository.

Use one way per agent. Two ways in the same agent can list each skill twice. Restart your agent after you install, or start a new session, if the skills don't appear.

Reviews need an agent that can start independent subagents. Where an agent cannot, `panel` reports the review as blocked instead of doing the review itself, and delivery stops before any step that needs a clean review. Implementation needs Git worktrees, and publishing requires suitable repository access.

### Install as a Claude Code plugin

In Claude Code, install every skill as one plugin:

```text
/plugin marketplace add jesselpalmer/codepail
/plugin install codepail@codepail
```

From a shell, the same commands are `claude plugin marketplace add jesselpalmer/codepail` and `claude plugin install codepail@codepail`. Plugin skills carry the plugin's name, so you run them as `/codepail:ci`, `/codepail:deliver` and so on. The plugin has no version number, so `claude plugin marketplace update codepail` followed by `claude plugin update codepail@codepail` brings it up to the latest commit. To remove it, run `claude plugin uninstall codepail@codepail`, then `claude plugin marketplace remove codepail`.

Use either the plugin or skills in `~/.claude/skills`, not both. With both, Claude Code lists each skill twice, for example as `ci` and `codepail:ci`. Codex and GitHub Copilot CLI install the same plugin from this repository. See [Install as a Codex or Copilot plugin](#install-as-a-codex-or-copilot-plugin).

### Claude apps and cloud sessions

Claude chats on claude.ai and in the desktop and mobile apps, Cowork, and cloud sessions such as Claude Code on the web load what is on your claude.ai account, not the folders or plugins on your computer. Add the plugin to your account once, and every new cloud session has all 17 skills, in any repository. You don't need to name one: ask for what you want, and Claude can choose a skill from its description.

1. On claude.ai, click **Plugins** in the sidebar, or **Customize** > **Plugins** in older layouts. Choose **Add** > **Add marketplace**, choose to add it from a repository, and enter `jesselpalmer/codepail`.
2. Open **Codepail** in that marketplace and click **Add**. Check that it's turned on in [your plugins](https://claude.ai/customize/plugins/yours).
3. Start a new cloud session. A session that is already open keeps what it started with.

To check it, type `/` in a session you don't need for anything else. The menu should list `codepail:ci`, `codepail:ready` and the others. Then start a fresh session for your real question, such as "Why is the Linux job red? Just explain it."

This needs only your own account, on any plan. On Team and Enterprise plans an owner decides whether you can add marketplaces. This repository is public, so adding it needs no GitHub connection. The repositories you work in still need their usual access. Loading a skill gives Claude no new permission: what it may push, merge or spend stays up to you and the session's settings.

- **Update:** choose **Check for updates** on the marketplace, or turn on **Sync automatically** there. The plugin follows the latest commit on `main`. Start a new session afterwards.
- **Turn off:** open the plugin in [your plugins](https://claude.ai/customize/plugins/yours) and use its switch, or **Remove** if it has none.
- **Remove:** choose **Add** > **Manage marketplaces**, open the menu beside `codepail`, and choose **Remove**. That removes the plugin too.

| In a cloud session | Likely reason | What to do |
| --- | --- | --- |
| No `codepail:` commands | The session is older than the plugin | Start a new session |
| Still none | The plugin is turned off, or only the marketplace was added | Turn it on or add it in your plugins |
| No way to add a marketplace | Your organization restricts it | Ask an owner, or [copy the skills into the repository](#without-an-account-plugin) |
| Each skill shows twice | Copies in the repository's `.claude/skills`, or uploaded skills | Keep the plugin or the copies, not both |
| Commands are there and Claude never picks one | Many other skills: Claude Code drops descriptions when all of them don't fit | Turn off plugins you don't use, or name the skill |
| Old behavior after an update | The marketplace wasn't refreshed | **Check for updates**, then a new session |
| "Missing prerequisite" | Only some skills were copied or uploaded | Use the plugin, which holds all of them |
| A step stops for a tool | The session has no subagents, GitHub access or network for it | The skill says what it needs, and does the rest |

What is known, as of 2026-12-24: with the plugin added to an account, a new hosted session listed all 17 skills under `/`, and so did a project thread. **Whether Claude picks them there without being asked, and how a skill runs there, hasn't been checked yet.** In a [small test outside hosted sessions](https://github.com/jesselpalmer/codepail/actions/runs/51542686281), it picked the right skill unasked in 2 of 2 runs, and the result was no better or worse than without skills. The steps follow Anthropic's documentation for [plugins](https://code.claude.com/docs/en/plugins/install) and [skills in cloud sessions](https://code.claude.com/docs/en/skills#skills-in-cowork-and-cloud-sessions). Installing this repository's marketplace with Claude Code 2.1.357 in an empty home folder listed all 17 skills with their full descriptions, in a project that isn't Codepail. Sessions in Claude Code on the web and threads in a project both load account plugins. Claude Code in your terminal does too, from version 2.1.273, when you sign in with `/login`. A session that runs on your own computer through Remote Control uses that computer's plugins and skills.

These skills expect a coding agent with a shell, Git and subagents, so they are most useful in Claude Code, locally or in the cloud. In a claude.ai chat without your repository, most of their steps stop early.

#### Without an account plugin

If you can't add the plugin to your account, put copies in a repository you control. From a Codepail checkout, this shows what it would copy into the repository's `.claude/skills` folder, with everything the skills depend on and all from one commit:

```sh
python3 scripts/stage_skills.py ../my-app
python3 scripts/stage_skills.py ../my-app --apply
```

Name skills after the folder, such as `../my-app ci ready`, to copy only those and what they need. Review the files and commit them there yourself, then start a new session on that repository. Run it again after `git pull` here to refresh the copies, or with `--remove --apply` to take them out. If a run stops partway, run it again. It changes only files it wrote, and stops if one was edited or a skill of the same name was already there. Don't commit the links that `install.py` makes, which point into your computer.

Hosted sessions and project threads read a repository's `.claude/skills`. Threads started before October 2026 and self-hosted environments don't. The copied skills are called `ci` and `ready`, without `codepail:`. Everybody who works in that repository gets them.

Each skill can also be uploaded to claude.ai as a ZIP from the [latest release](https://github.com/jesselpalmer/codepail/releases/tag/skills-latest), with **Add** > **Upload plugin**. Use that only for skills that stand alone, such as `ready`, `retro` or `triage`. Whether uploaded skills can find the others they need hasn't been checked, and uploaded copies don't update. Skills need code execution, which is under **Settings** > **Capabilities**, or with an owner on Enterprise plans.

### Install as a Codex or Copilot plugin

Codex and GitHub Copilot CLI read the same plugin files as Claude Code, so they install every skill as one plugin from this repository.

In Codex CLI:

```sh
codex plugin marketplace add jesselpalmer/codepail
codex plugin add codepail@codepail
```

In GitHub Copilot CLI:

```sh
copilot plugin marketplace add jesselpalmer/codepail
copilot plugin install codepail@codepail
```

Start a new session afterwards. In Codex, you can also add the marketplace and then pick the plugin from `/plugins`, which hasn't been checked yet. To update, run `codex plugin marketplace upgrade codepail` and then `codex plugin add codepail@codepail` again, or `copilot plugin update codepail`. To remove the plugin, run `codex plugin remove codepail@codepail` and `codex plugin marketplace remove codepail`, or `copilot plugin uninstall codepail` and `copilot plugin marketplace remove codepail`.

Use the plugin or skills in `~/.agents/skills`, not both, so each skill is listed once. On 2026-12-21, Codex CLI 0.179.0 and Copilot CLI 1.0.129 each installed the plugin from this repository in a fresh home folder, Copilot reporting all 17 skills, and updated and removed it. Running a skill through either plugin, and the Codex app, haven't been checked yet. If the skills don't appear, use [the skills CLI](#install-with-the-skills-cli) instead, and please report it with the [agent compatibility form](https://github.com/jesselpalmer/codepail/issues/new?template=3-agent-compatibility.yml).

### Install with Gemini CLI

Gemini CLI copies skills from this repository with its own command:

```sh
gemini skills install https://github.com/jesselpalmer/codepail.git --path skills
```

It asks you to confirm, then copies every skill folder into `~/.gemini/skills`. Add `--consent` to skip the question, or `--scope workspace` to install into the current project instead. To install one skill, point `--path` at its folder, such as `--path skills/prune`, and install the skills it needs the same way. They're listed under **Also installs** at the top. The copies don't change when this repository does, so run the same command again to update them. Remove one with `gemini skills uninstall deliver`, naming the skill.

Gemini CLI 0.74.1 installed all 17 skills this way on 2026-12-21, and `gemini skills list` showed them. It also installed one skill with `--path skills/prune`, replaced the copies when run again, and removed a skill with `gemini skills uninstall`. Running a skill after this install hasn't been checked yet.

### Install with the skills CLI

If you have Node.js 22.20 or later (what skills 1.11.0 requires) and use the [skills CLI](https://github.com/vercel-labs/skills), you can install without cloning. This is the way to install in Antigravity, Grok Build, OpenCode and most other agents that read `SKILL.md` skills:

```sh
npx skills add jesselpalmer/codepail -g --skill '*'
```

[`npx codepail`](https://www.npmjs.com/package/codepail) is a shorter way to run that command. It runs the latest skills CLI without asking first, as `npx skills add jesselpalmer/codepail` with `-g --skill '*'`, or with the options you give it instead, such as `npx codepail -p --skill prune`. Everything below about the skills CLI applies to it too. On 2026-12-21, `codepail` 0.0.1 installed all 17 skills this way in a fresh home folder and linked them into `~/.claude/skills` for Claude Code, which it detected.

By default the skills CLI keeps one copy of each skill in `~/.agents/skills` and links it into the folders of the agents you pick, such as `~/.claude/skills` for Claude Code. It asks which agents to install for; to name them instead, add `-a` followed by the agents, such as `-a opencode`. Use `-p` instead of `-g` to install into the current project. Update the copies with `npx skills update -g`, because they don't change when this repository does.

The skills CLI doesn't know which skills need others. Install every skill, or name each one listed under **Also installs** at the top, for example `npx skills add jesselpalmer/codepail -g --skill deliver --skill panel --skill prune`. To remove skills, name them, as in `npx skills remove -g deliver panel prune`. It won't warn you when another installed skill still needs one you remove.

Use one install method per skills folder, and in Claude Code, don't combine the skills CLI or the installer with [the plugin](#install-as-a-claude-code-plugin). The skills CLI replaces an entry that has the same name, including a link the installer made, and lists it under "overwrites" in its summary. The installer won't replace an entry the skills CLI made. It lists each one and stops without changing anything. If a skills folder is itself a link to a checkout's `skills` folder, remove that link before you use the skills CLI, for example with `rm ~/.claude/skills` without `-r` or a trailing slash. Otherwise the skills CLI writes its entries into the checkout, replacing the checkout's own skill folders. To switch from the skills CLI to the installer, first remove the skills by name with `npx skills remove -g`, as above. The skills CLI sends anonymous usage data; to turn that off, put `DISABLE_TELEMETRY=1` before `npx`.

### Install with the GitHub CLI

GitHub CLI 2.90.0 or later can install skills for most agents with `gh skill install`, which GitHub describes as a public preview. Name your agent with `--agent`, such as `claude-code`, `codex`, `gemini-cli`, `antigravity`, `cursor` or `opencode`:

```sh
gh skill install jesselpalmer/codepail --all --agent claude-code --scope user
```

Without `--scope user`, it installs into the current repository. Update with `gh skill update --all`. GitHub's documentation lists no command to remove skills, so delete the skill folders it installed. This way hasn't been checked with Codepail yet; if it doesn't work, use [the skills CLI](#install-with-the-skills-cli) and please report it.

### Install with the installer script

On macOS or Linux, use Python 3.9 or later. The installer uses only the standard library and links each skill folder into the folders your agents read. Clone into a location you plan to keep.

```sh
git clone https://github.com/jesselpalmer/codepail.git
cd codepail
python3 install.py
```

The installer links skills into folders on the computer where you run it, so only agents running on that computer see them. Local Claude Code sessions do, including ones you start from the Claude desktop app. Claude chats, Cowork and cloud sessions don't. See [Claude apps and cloud sessions](#claude-apps-and-cloud-sessions) to use the skills there.

The installer always links into the shared `~/.agents/skills` folder. It also links into the folder of each agent below that does not read the shared folder (as of December 2026), when it finds that agent's settings folder. Claude Code is one of these: it reads `~/.claude/skills`, not `~/.agents/skills`.

| Agent | Skills folder | When the installer links there |
| --- | --- | --- |
| Codex, Gemini CLI, Antigravity app and CLI, GitHub Copilot, Grok Build | `~/.agents/skills` | Always |
| Claude Code | `~/.claude/skills` | When `~/.claude` exists, or with `--agent claude` |
| Antigravity IDE | `~/.gemini/config/skills` | When `~/.gemini/config` or `~/.gemini/antigravity` exists, or with `--agent antigravity` |
| Any other agent that reads none of the folders above | That agent's skills folder | With `--into <folder>` |

The installer lists each folder it will use and marks the detected ones. If you installed Claude Code after running the installer, or the folders it printed don't include `~/.claude/skills`, rerun it with `python3 install.py --agent claude`. Rerunning is safe: links already in place are left as they are, and the installer changes nothing if it finds a conflicting entry. If it cannot read an agent's settings folder, it skips that agent's skills folder and says so. Use `--agent all` to link into the Claude Code and Antigravity IDE folders even when neither was detected. Use `--no-detect` to skip detected folders and link only into the shared folder and the ones you name. You can repeat `--agent` and `--into`.

Omit skill names to install every skill. To select a subset, add skill names to the command. For example, `python3 install.py deliver` installs `deliver` with `panel` and `prune`. You can give multiple names or preview with `python3 install.py --dry-run coordinate`. The installer works from any directory when invoked by path.

Before adding any link, it checks that the selected skills' files are present in this checkout and share one workflow version. It also checks every folder for conflicting entries, folders it cannot write to, and folders placed inside one another or inside this checkout's `skills` folder. Matching links are reused, and a skills folder that is, or links to, this checkout's `skills` folder counts as installed. It never replaces an existing folder or different link, and it lists every conflicting entry it finds. If a write fails midway, earlier links remain and you can rerun after resolving the error.

Restart your agent, or reload its skills with `/skills reload` in Gemini CLI, Copilot CLI or Antigravity CLI, if a new skill does not appear. Each skill also includes `agents/openai.yaml`, which gives Codex a display name and default prompt. Other agents ignore it.

### Uninstall

The installer only adds links, and the skills folders it had to create, so removing the links uninstalls the skills, and your checkout stays as it is. From the checkout's top folder, this command removes only the links that point into it. Run it first without `-delete` to preview what it will remove:

```sh
find -H ~/.agents/skills ~/.claude/skills ~/.gemini/config/skills -maxdepth 1 -type l -lname "$(pwd -P)/skills/*" -print -delete
```

Add any folder you passed with `--into` to the list. If the preview prints nothing, no links point into this checkout. That also happens when the checkout's path contains `[`, `*` or `?`, which `find` reads as a pattern; remove those links by name instead. `find` reports folders that don't exist, which is harmless. Links to other checkouts and folders you added yourself stay in place. If a skills folder is itself a link to this checkout's `skills` folder, remove that link instead, for example with `rm ~/.claude/skills` without `-r` or a trailing slash. Empty skills folders the installer created are harmless; remove them if you like. Then delete the checkout if you no longer want it. For skills installed with the skills CLI, remove them by name with `npx skills remove -g`, as described above.

### Updating an earlier installation

- **`agent-skills` is now Codepail.** The repository moved from `jesselpalmer/agent-skills` to `jesselpalmer/codepail`, and the skill names didn't change. GitHub redirects the old address, so existing clones keep working, but you can point yours at the new one with `git remote set-url origin https://github.com/jesselpalmer/codepail.git`. You don't need to rename your checkout folder. If you rename or move it anyway, the installer's links point nowhere. Remove them with the command under [Uninstall](#uninstall), replacing `$(pwd -P)` with the old path that the links show in `ls -l ~/.agents/skills`, and rerun the installer from the new location. If a skills folder is itself a link to the checkout's `skills` folder, remove that link instead, for example with `rm ~/.claude/skills`, and rerun the installer.
- **`ship` is now `deliver`.** Claude Code's built-in `/ship` command hid a skill with that name, so it was renamed. Use `/deliver`, `$deliver`, or ask for the deliver skill by name wherever you used `ship` before. Use `deliver` when you rerun the installer with skill names, because `python3 install.py ship` now stops with `Unknown skill 'ship'`. The installer does not remove the old entry. Once you pull this change, a linked `ship` entry points nowhere and is safe to remove. Remove it from each skills folder you installed into, such as `~/.agents/skills`, `~/.claude/skills`, `~/.gemini/config/skills`, and any folder you passed with `--into`. For example, run `rm ~/.agents/skills/ship` without `-r` or a trailing slash. Skip this for a skills folder that is itself a link to this checkout's `skills` folder. For a copied install, older copies of the other skills also refer to `ship`, so replace the old `ship` folder along with every copied skill, as described under **Copied, customized, or linked elsewhere**.
- **Linked to this checkout.** From the checkout, run `git pull --ff-only` and rerun the installer with the same skill names and any `--agent`, `--into`, or `--no-detect` options you used before. Existing links pick up edits immediately. Rerunning adds any newly required links, including in every agent folder it detects now. The first rerun after updating from an installer without agent folders may therefore add links in `~/.claude/skills` or `~/.gemini/config/skills`. A conflicting entry in any of those folders stops the whole run. Use `--no-detect` to leave detected folders alone.
- **Copied, customized, or linked elsewhere.** Compare existing files first. Preserve customizations and move conflicting entries outside skill discovery directories before installing. If an agent's skills folder is itself a link into another clone, remove only that link, for example with `rm ~/.claude/skills`, without `-r` or a trailing slash. Then rerun the installer. Don't move entries out of the clone. For manual installation, copy the selected folders and all prerequisites from one revision into the same skills folder. Refresh them together. This set uses workflow version 3 for delivery cleanup. Replace older copies together, including the helper scripts in Deliver’s and Prune’s `scripts` folders. Check for project-local copies with the same names.
- **Missing prerequisite.** Earlier standalone copies of `ship` (now `deliver`) and `coordinate` included their own review instructions. Use one compatible set of siblings. For example, `deliver` reads the shared cleanup rules in `prune`. A missing prerequisite can block the affected stage. Reinstall the outer skill and its prerequisites together. A skill that finds a prerequisite missing suggests rerunning `install.py`. If you installed with the skills CLI, run `npx skills add jesselpalmer/codepail -g` with a `--skill` for the outer skill and for each one listed under **Also installs** instead. For Gemini CLI, install the missing skill's folder with `--path` the same way. If you use a plugin, update it. Dependency audits can still report findings independently.

## Compatibility

Every skill follows the [Agent Skills specification](https://agentskills.io/specification), which `tests/test_skills.py` checks. The table below records end-to-end checks in each agent: whether the installed skills appear, whether a read-only skill runs, and which tool the agent offers for starting the independent reviewers that `panel` needs.

| Agent | Skills appear | Read-only skill runs | Subagent tool | Checked |
| --- | --- | --- | --- | --- |
| Codex CLI 0.162.1 | All 17 | `prune` | `spawn_agent` | 2026-12-14 |
| GitHub Copilot CLI 1.0.103 | All 17 | `prune` | `task` | 2026-12-14 |
| Claude Code 2.1.336 | All 17 | `prune` | `Agent` | 2026-12-14 |
| Gemini CLI 0.73.0 | All 17 | Not checked (needs a paid API key) | Not checked (needs a paid API key) | 2026-12-14 |
| Antigravity CLI 1.5.31 | All 17 | Not completed in headless mode (see below) | `invoke_subagent` | 2026-12-14 |
| Antigravity IDE | Not yet checked | Not yet checked | Not yet checked | |
| Grok Build | Not yet checked | Not yet checked | Not yet checked | |

Codex lists a skill twice when both a project's `.agents/skills` and `~/.agents/skills` contain it. Claude Code, Copilot, Gemini CLI and Antigravity CLI listed each skill once in these checks, even with copies in several folders. Grok Build also reads `~/.claude/skills`, so it may list each skill twice when the installer has also linked into that folder. Gemini CLI loads a project's own skills only in folders you trust, but always loads `~/.agents/skills`. Since June 2026, Gemini CLI needs a paid Gemini API key or a Code Assist Standard or Enterprise license. Personal Google accounts use Antigravity CLI instead.

Agents that ask before running commands, such as Claude Code, Copilot CLI and Gemini CLI, can stop for approval at the Git commands a skill runs, even in read-only skills like `prune`. Claude Code runs plain read-only Git commands in your working folders without asking, but asks about other forms, such as a `cd` into another folder before Git. To skip the prompts, allow each read-only form you see in that agent's permission settings, such as `git --no-optional-locks status`. Avoid a rule that allows all of `git`, which would also allow deleting branches. Run skills in Antigravity CLI's interactive mode. Its headless mode (`agy -p`) can't ask for permission, so it ends a run at the first command it isn't already allowed to run.

The `codepail` plugin was checked separately on 2026-12-20: Claude Code 2.1.336, loading it with `--plugin-dir`, listed all 17 skills as `codepail:<skill>` and ran `/codepail:prune` headless, which returned the read-only inventory. Installing and removing it from the marketplace was checked the same day with Claude Code 2.1.353 and Codex CLI 0.179.0, and on 2026-12-21 with Codex CLI 0.179.0 and Copilot CLI 1.0.129, without running a skill.

To check another agent, restart it and ask it to list its skills. If they are missing, rerun the installer with `--into` followed by its skills folder, restart the agent, and check again. Then run `prune` in a Git repository and confirm it returns a read-only inventory. Please report results, good or bad, with the [agent compatibility form](https://github.com/jesselpalmer/codepail/issues/new?template=3-agent-compatibility.yml).

## How the skills work together

```text
deps          Finds and verifies dependency problems
  coordinate  Schedules independent items
    deliver   Takes one change through its requested stopping point
      panel   Reviews the exact candidate and returns a verdict
      prune   Supplies the cleanup rules for eligible merged resources
```

The same lead follows the linked instructions. Each step returns to its caller. Entering another skill never expands permissions, resets the stopping point, or starts another management layer.

### From backlog to handoff

Run `do-the-things` in a chat in your project when you want your agent to choose the work and carry it through. With no arguments it uses the current project goal. One lead checks the backlog against the code with `reconcile`, ranks the gaps with `triage`, delivers a bounded group of top priorities with `coordinate`, and finishes with `wrap`. When the best next step is organizing issues, resolving a design decision, or protecting risky behavior with tests, the lead uses `backlog`, `design`, or `coverage` and returns to the same queue. It revisits priorities as changes land. Tracker corrections stay proposals unless you request updates.

| Prompt | Stopping point |
| --- | --- |
| `do-the-things Plan only for the pilot.` | Get a read-only assessment and ranked queue. |
| `do-the-things Improve accessibility. Two items, local only.` | Keep reviewed changes local. |
| `do-the-things Spend up to two hours on onboarding. Leave PRs open.` | Count discovery in the two hours. Report any unfinished work. |
| `do-the-things` | Deliver through eligible merges and leave a handoff. |

Install just this workflow and its prerequisites with `python3 install.py do-the-things`.

### Choosing the next step

Use `backlog` to prepare issues, split or consolidate work, and migrate lists while accounting for every source item. It proposes changes by default. For writes, specify the destination, selection, and operations, for example `backlog Create only the two proposed issues in owner/repo. Leave the source checklist intact.`

Use `reconcile` to check whether the tracker matches the code. It proposes corrections first. Name the records and changes if you want tracker updates. Run `triage` for a recommended next action, ranked work an agent can start, decisions, dependencies, and cleanup suggestions. It flags quick wins within the ranking, explains material differences from recorded priorities, and summarizes changes when a prior triage is available. Ask for one pick to narrow the result. Triage leaves the tracker alone. To turn a recommendation into work, name the delivery step and its limits in the same request.

```text
reconcile Check the onboarding milestone against main. Leave the tracker alone.
triage Rank what remains. Then use the coordinate skill on the top two ready items, local only.
ready Assess the resulting onboarding flow for the beta. List any missing evidence.
```

`design` develops a proposal, gathers independent feedback through `panel`, and revises the proposal. For a UI handoff it produces responsive mockups, adds runnable HTML when interaction matters, and connects source requirements to decisions and acceptance tests. It reports what was verified on the actual artifacts and what still blocks implementation. You can also request a lightweight sketch or technical proposal.

```text
design Prepare a checkout handoff for issue #42. Save desktop and mobile mockups and an interactive HTML prototype in docs/design/checkout. Include failed payment recovery. Leave the app and issue unchanged.
```

`ready` assesses whether an existing result meets a specific launch goal. `release` starts with a version plan and draft notes. Specify preparation, tagging, or publication and its destination separately when you want those actions. A readiness verdict alone grants no publication authority.

### Housekeeping

Run `retro` in the chat where the work happened. From a chat where the skill has not run, name it, as in `retro prune`, to review its latest run in the project history your agent can read. When each run had its own chat, try `retro How have the skills worked across this project?` to review recent runs together. In Codex you can also select **Retro (Review a Skill Run)** in the picker. It compares the run with current skill instructions, identifies what to keep, and ranks changes that could prevent repeated corrections. It can also recommend no change. Try `retro Focus on the handoff from triage to delivery` or `retro plan` for an ordered implementation plan. Every form reports in chat without making changes. Install independently with `python3 install.py retro`.

`wrap` summarizes one session. `prune` inventories the selected repository, including leftovers from earlier sessions. Both default to reporting. For cleanup limited to the current session, try `wrap Remove this session’s eligible merged worktrees and leave a handoff here`. Run `prune local`, `prune remote`, or `prune worktrees` to request removal of eligible resources in that category. **`prune all` requests deletion across all three categories.** Uncertain items stay in place with a reason. The shared cleanup rules also apply to `deliver`, which automatically reclaims verified private resources it created after confirmed merge and final use. This includes isolated installs, fixtures, caches and test output. Keep evidence and deliverables outside disposable paths. See [local deletion prerequisites](skills/prune/SKILL.md#guarded-local-deletion).

### Independent reviews

Try `panel Review this PR`, `panel Review my uncommitted changes`, or `panel Review this plan`. A direct panel defaults to three perspectives. It reports evidence, disagreements, and a verdict of **CLEAN**, **FINDINGS**, or **BLOCKED**. It posts nothing to GitHub. Ask “Is this safe to merge?” to include how the change works with the target branch.

During delivery, a small low-risk change gets one reviewer. Higher risks get additional perspectives. Each reviewer starts fresh without implementation discussion or previous verdicts. The lead tracks unresolved issues across passes. A revised candidate gets fresh reviews from all required perspectives.

### One change or a queue

Implementation runs require automated coverage and evidence that the change works. Expect the test commands, results, and an observed outcome for each requirement. For UI changes you also get screenshots or video of the running change. Missing required proof blocks delivery, including local completion.

With `deliver`, the lead implements one task and stops after its result. With `coordinate`, the lead schedules up to five simultaneous helpers by default, subject to runtime limits. Workers, fixers, and reviewers share those slots. The coordinator advances other items while one waits for CI. It keeps the original deadline and item limits on resume and reports how far the combined changes meet your goal.

Both use the same per-item checks. Publication requires local verification and clean independent review. Repository permissions, protections, and required approvals still apply. You can ask to leave a PR open and still wait for CI. Merges need a way to protect the reviewed change and its integration with the target. Without that guarantee the lead holds the merge and flags any independent automation. After a merge, cleanup keeps worktrees with unfamiliar ignored files and branches that cannot be safely deleted at the reviewed revision.

Use `ci` to investigate failing checks before deciding whether to fix code or retry a job. Diagnosis alone makes no remote changes. `ci Fix the failing tests` routes repairs through `coordinate` and keeps them local. Ask explicitly for a PR, merge, or rerun if needed.

Delivery checks start early, including during dependency audits on delivery runs. Informed merge instructions can cover the usual automatic deployment. Unexpected environments, manual deployments, releases and package publication need separate authority.

**Check exceptions.** A proven unrelated baseline failure can proceed to review and PR with passing focused tests and disclosure. Merging with that failure or disabled CI needs explicit informed permission. Disabled checks need passing local equivalents. The same substitutes suffice under ordinary merge authority when provider evidence ties a billing block alone to the affected jobs. Exceptions need a PR record and all other safeguards. Add `require green CI` to require actual remote passes. See [Deliver’s merge rules](skills/deliver/SKILL.md#decide-whether-checks-permit-merge).

### Test coverage

Run `coverage` to find high-risk gaps, add local tests, and verify which regressions they catch. Narrow the scope with a feature, diff, or coverage target. For a read-only report, try `coverage Audit only. What could break in this PR without failing a test?` The skill works with or without a coverage report.

For larger requests, `coverage` can rank overlapping gaps with `triage`, diagnose failed checks with `ci`, and prepare a handoff with `wrap`. Ask for independent review to use `panel`. One delivery uses `deliver` and a queue uses `coordinate`. Internal routing keeps changes local unless you request publication.

```text
coverage Strengthen retry tests and have the panel skill review the result locally.
coverage Cover the two highest-risk independent gaps in parallel. Leave both PRs open.
```

If you installed the original standalone skill, rerun `python3 install.py coverage` to link its helpers.

### Dependency maintenance

Audits inspect manifests and locks locally, prefer matching against a current public advisory snapshot, and reuse verified cached artifacts for isolated installs. They report private advisory gaps, install evidence, version drift and deprecations separately. Lookups that disclose inventory require approval for that data and destination.

Start with `deps audit only` for a prioritized report. Bare `deps` requests repairs through eligible merges. It covers vulnerabilities, broken dependency resolution, and actionable install warnings. It can reuse suitable Dependabot PRs after checking the exact revision. After a merge it checks the target and reports outstanding risks.

| Prompt | Scope |
| --- | --- |
| `deps security only` | Limit repairs to vulnerabilities. Continue through eligible merges. |
| `deps security only, local only` | Prepare and review security fixes without remote changes. |
| `deps include routine updates, leave PRs open` | Include compatible upgrades and stop before merging. |
| `deps include major upgrades` | Also consider optional breaking migrations. Continue through eligible merges. |

## Development and feedback

See [CONTRIBUTING.md](CONTRIBUTING.md) to set up the repository, run the tests and checks, and write commits and pull requests. Commits follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/).

To report a bug, a skill misfire or how the skills ran in your agent, or to ask for a change, [open an issue](https://github.com/jesselpalmer/codepail/issues/new/choose) and pick the form that fits. [CONTRIBUTING.md](CONTRIBUTING.md#report-a-bug-or-ask-for-a-change) describes each one. Report security problems privately, as [SECURITY.md](SECURITY.md) explains. Changes in each release are listed in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
