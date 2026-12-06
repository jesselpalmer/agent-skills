# Agent skills

Reusable skills for software development in Codex. Each skill lives in its own folder under [`skills/`](skills/).

| Skill | When to use it | What happens |
| --- | --- | --- |
| [`$ship`](skills/ship/SKILL.md) · Ship One Task | You know the exact change you want. | Codex implements it, gets independent reviews, handles at most one PR, and stops. |
| [`$coordinate`](skills/coordinate/SKILL.md) · Project Coordinator | You have a broader goal or several issues. | Codex splits the work into independent changes and keeps them moving in parallel. |
| [`$deps`](skills/deps/SKILL.md) · Dependency Maintenance | You want to investigate or fix dependency issues. | Codex checks package warnings, advisories, and Dependabot PRs. Repairs use `$coordinate`. |
| [`$panel`](skills/panel/SKILL.md) · Independent Review Panel | You want a second opinion on code, a plan, a design, or a skill. | Fresh reviewers examine the same version independently. You get one read-only report with evidence and a verdict. |

> **`$ship`, `$coordinate`, and `$deps` can push branches, open and merge pull requests, and clean up merged branches and worktrees.** Add `local only` to keep repairs local. Repository permissions and branch protections still apply. Standalone `$panel` is read-only.

### Try it

Open a project in Codex and pick a skill and stopping point.

| Stop after | One task | Broader goal |
| --- | --- | --- |
| Local review | `$ship Fix the checkout focus trap. Local only.` | `$coordinate Improve keyboard navigation. Local only, up to two changes.` |
| Opening PRs | `$ship Fix issue #42. Leave the PR open.` | `$coordinate Update dependencies. Leave PRs open for my review.` |
| Merging eligible PRs | `$ship Preserve the cart after a failed payment.` | `$coordinate Finish the onboarding redesign using the design spec.` |

### Dependency maintenance

Start with `$deps audit only` for a report. **Bare `$deps` requests fixes, independent local review, publication, eligible merges, and cleanup.** It covers vulnerabilities, broken dependency resolution, and actionable install warnings. It can reuse suitable Dependabot PRs after checking the exact revision.

| Prompt | Scope |
| --- | --- |
| `$deps security only, local only` | Prepare and review security fixes without remote changes. |
| `$deps include routine updates, leave PRs open` | Include compatible upgrades and stop before merging. |
| `$deps include major upgrades` | Also consider optional breaking migrations. Continue through eligible merges. |

Audits work independently. For repairs, install `$coordinate` too or keep its folder alongside `deps`. If it is missing, the run stops after the audit.

### Independent review

Try `$panel Review this PR`, `$panel Review my uncommitted changes`, or `$panel Review this design for usability, accessibility, and implementation risk`. Provide the target when it is not already clear from the chat.

On its own, `$panel` defaults to three fresh reviewers with distinct questions. They can work in parallel or take turns. The lead checks the evidence, preserves unresolved disagreements, and reports **CLEAN**, **FINDINGS**, or **BLOCKED**. It leaves the target unchanged and posts nothing to GitHub.

### How delivery uses reviews

With `$ship`, the main agent implements the task and delegates review. With `$coordinate`, one coordinator manages up to five simultaneous subagents, subject to session limits. Workers and reviewers share those slots. You can ask for fewer.

When available, `$panel` supplies the review step in `$ship` and `$coordinate`. Dependency repairs use that same step through `$coordinate`. A small low-risk edit gets one reviewer. Higher risks call for additional perspectives. Reviewers see the requirements and code without the implementation conversation or previous verdicts. For example, one reviewer can trace checkout logic while another tests keyboard navigation and a third checks access to receipts.

Delivery skills keep fixes local until checks pass, every finding is accounted for, and all required reviewers report a clean result on the same change. A revised commit gets fresh reviews. If the session cannot provide an independent reviewer, that item waits.

**CI billing exception.** The workflow permits a merge when provider evidence shows that cost alone prevented checks from running, equivalent checks passed locally, and repository rules permit it. You can require green CI in your prompt. The skill is a set of instructions. Use repository protections for rules that need enforcement.

## Install skills

Use a Codex environment with independent subagents for reviews and Git worktrees for implementation. Publishing also requires authenticated access to the repository host. You can install `$panel` alone. The delivery skills retain their independent review instructions when it is absent.

For a new installation on macOS or Linux, clone the repository into a directory you plan to keep.

```sh
git clone https://github.com/jesselpalmer/agent-skills.git
cd agent-skills
```

From the repository root, link the skills into your personal Codex skills directory. To install just one, keep only its name on the `for` line. Changes in this checkout will apply to the linked skills.

```sh
mkdir -p "$HOME/.agents/skills"
for skill in ship coordinate deps panel; do
  target="$HOME/.agents/skills/$skill"
  if [ -e "$target" ] || [ -L "$target" ]; then
    echo "Keeping the existing installation at $target."
  else
    ln -s "$PWD/skills/$skill" "$target"
  fi
done
```

You can also copy selected skill folders into your personal skills directory. Restart Codex if a skill does not appear. See the [Codex skills guide](https://learn.chatgpt.com/docs/build-skills) for installation locations.

## Feedback

For a bug report, include the prompt, what you expected, what happened, and any relevant Codex or repository constraints. Remove credentials and private project details before [opening an issue](https://github.com/jesselpalmer/agent-skills/issues).

## License

[MIT](LICENSE)
