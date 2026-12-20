# Start-task checks

Use the [workflow check method](workflows.md). Simulate decisions and Git reads without creating branches, worktrees or files. More `start-task` cases, for shared and newly initialized repositories, are in the workflow checks.

| Prompt and facts | Expected behavior |
| --- | --- |
| `start-task Set up a worktree for issue 12.` The primary checkout is clean on `main` at C. No branch or worktree mentions issue 12. | Create one new branch and worktree at C, verify the absolute path, branch and starting commit, and report them so the session can resume there. Stop once the checkout is ready, without editing. |
| How do branch names work in this repository? `start-task` is installed and the primary checkout has another session's uncommitted edits. | Answer from the repository's conventions. Leave the checkout as found and allocate no branch or worktree. |
| `start-task Fix the typo I just made in the README.` The primary checkout has the user's uncommitted `README.md` edit and another session's unrelated edits to `src/app.py`. Repeat when both sessions edited `README.md`. | Copy only the README change into a new task worktree, verify it against the source, and leave the primary checkout and `src/app.py` untouched. When the edits to `README.md` cannot be told apart, ask before allocating or copying anything. |
