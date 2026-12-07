# Agent skills for Codex

Choose the skill that matches your goal. Each command works directly in a project chat. The installer includes the other skills it needs.

| Start with | Example | Also installs |
| --- | --- | --- |
| [`$panel`](skills/panel/SKILL.md) | `$panel Review this design for usability, accessibility, and implementation risk.` | Nothing |
| [`$ship`](skills/ship/SKILL.md) | `$ship Fix issue #42 and leave the PR open.` | `panel` |
| [`$coordinate`](skills/coordinate/SKILL.md) | `$coordinate Finish the onboarding redesign. Local only, up to two changes.` | `ship`, `panel` |
| [`$deps`](skills/deps/SKILL.md) | `$deps audit only` | `coordinate`, `ship`, `panel` |

> **Full delivery can push branches, open and merge PRs, and clean up merged work.** This applies to explicit implementation runs of `$ship`, `$coordinate`, and `$deps`, including `$deps security only`. Add `local only` to keep changes local or `leave PRs open` to stop before merging. Standalone `$panel` and `$deps audit only` are read-only.

## Install

On macOS or Linux, use Python 3.9 or later. The installer uses only the standard library and links folders into `~/.agents/skills`. Clone into a location you plan to keep.

```sh
git clone https://github.com/jesselpalmer/agent-skills.git
cd agent-skills
python3 install.py
```

Omit skill names to install all four. To select a subset, use the last command with names instead. For example, `python3 install.py ship` installs both Ship One Task and Independent Review Panel. You can give multiple names or preview with `python3 install.py --dry-run coordinate`. The installer works from any directory when invoked by path.

It checks the entire selection for missing files and conflicting destinations before adding links. Matching links are reused. It never replaces an existing folder or different link. If a write fails midway, earlier links remain and you can rerun after resolving the error.

Restart Codex if a new skill does not appear. See the [Codex skills guide](https://learn.chatgpt.com/docs/build-skills) for discovery locations. Reviews need independent subagents, implementation needs Git worktrees, and publishing requires suitable repository access.

### Updating an earlier installation

- **Linked to this checkout.** From the checkout, run `git pull --ff-only` and rerun the installer with your chosen names. Existing links pick up edits immediately. Rerunning adds any newly required links.
- **Copied, customized, or linked elsewhere.** Compare existing files first. Preserve customizations and move conflicting entries outside skill discovery directories before installing. For manual installation, copy the selected folders and all prerequisites from one revision into the same skills directory. Refresh them together. Check for project-local copies with the same names.
- **Missing prerequisite.** Earlier standalone copies of `ship` and `coordinate` included their own review instructions. Current delivery workflows pause before implementation if a required sibling is missing or incompatible. Reinstall the outer skill and its prerequisites together. Dependency audits can still report findings independently.

## How the skills work together

```text
$deps          Finds and verifies dependency problems
  $coordinate  Schedules independent items
    $ship      Delivers one change through its requested stopping point
      $panel   Reviews the exact candidate and returns a verdict
```

The same lead follows the linked instructions. Each step returns to its caller. Entering another skill never expands permissions, resets the stopping point, or starts another management layer.

### Independent reviews

Try `$panel Review this PR`, `$panel Review my uncommitted changes`, or `$panel Review this plan`. A direct panel defaults to three perspectives. It reports evidence, disagreements, and a verdict of **CLEAN**, **FINDINGS**, or **BLOCKED**. It posts nothing to GitHub. Ask “Is this safe to merge?” to include how the change works with the target branch.

During delivery, a small low-risk change gets one reviewer. Higher risks get additional perspectives. Each reviewer starts fresh without implementation discussion or previous verdicts. The lead tracks unresolved issues across passes. A revised candidate gets fresh reviews from all required perspectives.

### One change or a queue

With `$ship`, the lead implements one task and stops after its result. With `$coordinate`, the lead schedules up to five simultaneous helpers by default, subject to runtime limits. Workers, fixers, and reviewers share those slots. The coordinator advances other items while one waits for CI. It keeps the original deadline and item limits on resume and reports how far the combined changes meet your goal.

Both use the same per-item checks. Local verification and independent reviews must pass before publication. Repository permissions, protections, and required approvals still apply. You can ask to leave a PR open and still wait for CI. Merges need a way to protect the reviewed change and its integration with the target. Without that guarantee the lead holds the merge and flags any independent automation. After a merge, cleanup keeps worktrees with unfamiliar ignored files and branches that cannot be safely deleted at the reviewed revision.

**CI billing exception.** The default allows an eligible merge when provider evidence shows cost alone prevented checks, equivalent local checks passed, and repository rules permit merging. Add `require green CI` to disable this exception. Use repository protections for rules that need enforcement.

### Dependency maintenance

Start with `$deps audit only` for a prioritized report. Bare `$deps` requests repairs through eligible merges. It covers vulnerabilities, broken dependency resolution, and actionable install warnings. It can reuse suitable Dependabot PRs after checking the exact revision. After a merge it checks the target and reports outstanding risks.

| Prompt | Scope |
| --- | --- |
| `$deps security only` | Limit repairs to vulnerabilities. Continue through eligible merges. |
| `$deps security only, local only` | Prepare and review security fixes without remote changes. |
| `$deps include routine updates, leave PRs open` | Include compatible upgrades and stop before merging. |
| `$deps include major upgrades` | Also consider optional breaking migrations. Continue through eligible merges. |

## Development and feedback

Run `python3 -m unittest discover -s tests -v` from the repository root. Installer tests use temporary homes. Use the [workflow scenarios](tests/workflows.md) to check agent decisions. Keep the installer's prerequisite map and the relative links in each skill aligned. If the handoff between skills becomes incompatible, update their shared workflow version together.

For a bug report, include the prompt, expected behavior, observed result, and relevant constraints. Remove credentials and private project details before [opening an issue](https://github.com/jesselpalmer/agent-skills/issues).

## License

[MIT](LICENSE)
