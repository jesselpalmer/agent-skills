# Agent skills

Reusable skills for software development in Codex. Each skill lives in its own folder under [`skills/`](skills/).

| Skill | When to use it | What happens |
| --- | --- | --- |
| [`$ship`](skills/ship/SKILL.md) · Ship One Task | You know the exact change you want. | Codex implements it, gets independent reviews, handles at most one PR, and stops. |
| [`$coordinate`](skills/coordinate/SKILL.md) · Project Coordinator | You have a broader goal or several issues. | Codex splits the work into independent changes and keeps them moving in parallel. |

> **An unrestricted run can push branches, open and merge pull requests, and clean up merged branches and worktrees.** Start with `local only` to inspect the results before publishing anything. Repository permissions and branch protections still apply.

### Try it

Open a project in Codex and pick a skill and stopping point. Either skill can stop locally, leave PRs open, or continue through merge.

| Stop after | One task | Broader goal |
| --- | --- | --- |
| Local review | `$ship Fix the checkout focus trap. Local only.` | `$coordinate Improve keyboard navigation. Local only, up to two changes.` |
| Opening PRs | `$ship Fix issue #42. Leave the PR open.` | `$coordinate Update dependencies. Leave PRs open for my review.` |
| Merging eligible PRs | `$ship Preserve the cart after a failed payment.` | `$coordinate Finish the onboarding redesign using the design spec.` |

### How review works

With `$ship`, the main agent implements the task and delegates review. With `$coordinate`, one coordinator manages up to five simultaneous subagents, subject to session limits. Workers and reviewers share those slots. You can ask for fewer.

Every change gets a fresh reviewer who sees the requirements and code without the implementation conversation or previous verdicts. Higher-risk changes get additional perspectives. For example, one reviewer can trace checkout logic while another tests keyboard navigation and a third checks access to receipts.

Both skills keep fixes local until checks pass, every finding is accounted for, and all required reviewers report a clean result on the same change. A revised commit gets fresh reviews. If the session cannot provide an independent reviewer, that item waits.

**CI billing exception.** The workflow permits a merge when provider evidence shows that cost alone prevented checks from running, equivalent checks passed locally, and repository rules permit it. You can require green CI in your prompt. The skill is a set of instructions. Use repository protections for rules that need enforcement.

## Install either or both skills

Use a Codex environment with Git worktrees and independent subagents. Publishing also requires authenticated access to the repository host.

For a new installation on macOS or Linux, clone the repository into a directory you plan to keep.

```sh
git clone https://github.com/jesselpalmer/agent-skills.git
cd agent-skills
```

From the repository root, link the skills into your personal Codex skills directory. To install just one, keep only its name on the `for` line. Changes in this checkout will apply to the linked skills.

```sh
mkdir -p "$HOME/.agents/skills"
for skill in ship coordinate; do
  target="$HOME/.agents/skills/$skill"
  if [ -e "$target" ] || [ -L "$target" ]; then
    echo "Keeping the existing installation at $target."
  else
    ln -s "$PWD/skills/$skill" "$target"
  fi
done
```

You can also copy either skill folder into your personal skills directory. Each works independently. Restart Codex if a skill does not appear. See the [Codex skills guide](https://learn.chatgpt.com/docs/build-skills) for installation locations.

## Feedback

For a bug report, include the prompt, what you expected, what happened, and any relevant Codex or repository constraints. Remove credentials and private project details before [opening an issue](https://github.com/jesselpalmer/agent-skills/issues).

## License

[MIT](LICENSE)
