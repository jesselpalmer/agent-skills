# Agent skills

Reusable skills for software development in Codex. Each skill lives in its own folder under [`skills/`](skills/).

## Project Coordinator for Codex

Give [`$coordinate`](skills/coordinate/SKILL.md) a software goal. It splits the work into changes that can land independently, assigns each one a branch and Git worktree, and keeps the next task moving while other changes are under review. You can start with a feature, a design, or an issue list.

> **An unrestricted run can push branches, open and merge pull requests, and clean up merged branches and worktrees.** Start with `local only` to inspect the results before publishing anything. Repository permissions and branch protections still apply.

### Try it

Open a project in Codex and pick the stopping point you want.

| Stop after | Prompt |
| --- | --- |
| Local review | `$coordinate Improve keyboard navigation in checkout. Local only, up to two changes.` |
| Opening PRs | `$coordinate Update outdated dependencies. Leave PRs open for my review.` |
| Merging eligible PRs | `$coordinate Finish the onboarding redesign using the existing design spec.` |

### How review works

One coordinator manages up to five simultaneous subagents, subject to session limits. Workers and reviewers share those slots. You can ask for fewer.

Every change gets a fresh reviewer who sees the requirements and code without the implementation conversation or previous verdicts. Higher-risk changes get additional perspectives. For example, one reviewer can trace checkout logic while another tests keyboard navigation and a third checks access to receipts.

The coordinator keeps fixes local until checks pass, every finding is accounted for, and all required reviewers report a clean result on the same change. A revised commit gets fresh reviews. If the session cannot provide an independent reviewer, that item waits.

**CI billing exception.** The workflow permits a merge when provider evidence shows that cost alone prevented checks from running, equivalent checks passed locally, and repository rules permit it. You can require green CI in your prompt. The skill is a set of instructions. Use repository protections for rules that need enforcement.

### Install Project Coordinator

Use a Codex environment with Git worktrees and independent subagents. Publishing also requires authenticated access to the repository host.

For a new installation on macOS or Linux, clone the repository into a directory you plan to keep.

```sh
git clone https://github.com/jesselpalmer/agent-skills.git
cd agent-skills
```

From the repository root, link the skill into your personal Codex skills directory. Changes in this checkout will then apply to the installed skill.

```sh
mkdir -p "$HOME/.agents/skills"
target="$HOME/.agents/skills/coordinate"
if [ -e "$target" ] || [ -L "$target" ]; then
  echo "An installation already exists at $target. Compare it with skills/coordinate before changing it."
else
  ln -s "$PWD/skills/coordinate" "$target"
fi
```

You can also copy the entire `skills/coordinate` folder into your personal skills directory. Restart Codex if the skill does not appear. See the [Codex skills guide](https://learn.chatgpt.com/docs/build-skills) for installation locations.

## Feedback

For a bug report, include the prompt, what you expected, what happened, and any relevant Codex or repository constraints. Remove credentials and private project details before [opening an issue](https://github.com/jesselpalmer/agent-skills/issues).

## License

[MIT](LICENSE)
