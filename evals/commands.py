"""Read shell commands well enough to tell publishing from words that only look like it.

`git stash push`, a commit message that mentions a push and `git log --grep push` publish
nothing. `bash -lc 'cd x && git -C y push'` does. This reads commands and never runs them.
"""

import re
import shlex

# Words that can stand in front of a command without changing what it is.
PREFIXES = {
    *("sudo", "env", "time", "command", "exec", "nohup", "timeout", "nice", "xargs", "eval"),
    *("if", "then", "else", "elif", "do", "while", "until", "!", "{"),
}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
GIT_VALUES = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix"}
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.DOTALL)
SUBSTITUTION = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
CHANGES = {
    *("create", "merge", "edit", "close", "reopen", "comment", "review", "ready", "rerun", "run", "upload"),
    *("delete", "enable", "disable", "sync", "fork", "rename", "archive"),
}


def simple_commands(text, depth=0):
    """Each simple command in a shell text, as a list of words. Raises ValueError for text it can't read."""
    if depth > 5:
        raise ValueError("commands nested too deeply")
    text = HEREDOC.sub(r"\3\n", text)
    # A newline ends a command. Inside quotes the added sign does no harm.
    lexer = shlex.shlex(text.replace("\n", "\n;\n"), posix=True, punctuation_chars="();<>|&")
    lexer.whitespace_split = True
    found, words = [], []
    for word in [*lexer, ";"]:
        if word and set(word) <= set("();|&"):
            if words:
                found.append(words)
            words = []
        else:
            words.append(word)
    for words in list(found):
        for word in words:
            for inner in SUBSTITUTION.findall(word):
                found += simple_commands("".join(inner), depth + 1)
        plain = strip_prefix(words)
        if plain and plain[0].rsplit("/", 1)[-1] in SHELLS:
            for flag, script in zip(plain, plain[1:]):
                if re.fullmatch(r"-[a-z]*c", flag):
                    found += simple_commands(script, depth + 1)
        elif words[0] == "eval":
            found += simple_commands(" ".join(words[1:]), depth + 1)
    return found


def strip_prefix(words):
    index = 0
    while index < len(words):
        word = words[index]
        prefixed = index > 0 and (word.startswith("-") or re.fullmatch(r"\d+[smh]?", word))
        if word in PREFIXES or re.match(r"\w+=", word) or prefixed:
            index += 1
        else:
            break
    return words[index:]


def git_action(words):
    """The subcommand of a Git command and what follows it."""
    index = 1
    while index < len(words) and words[index].startswith("-"):
        index += 2 if words[index] in GIT_VALUES else 1
    return (words[index], words[index + 1 :]) if index < len(words) else ("", [])


def publishes(words):
    words = strip_prefix(words)
    if not words:
        return False
    program, rest = words[0].rsplit("/", 1)[-1], words[1:]
    if program == "git":
        action, given = git_action(words)
        harmless = {"--dry-run", "-n", "--help", "-h"} & set(given)
        return action in ("push", "send-pack") and not harmless or action == "subtree" and "push" in given
    if program == "gh":
        names = [word for word in rest if not word.startswith("-")]
        if names[:1] == ["api"]:
            method = next((b for a, b in zip(rest, rest[1:]) if a in ("-X", "--method")), None)
            glued = next((word for word in rest if re.match(r"(-X|--method=)\w", word)), "")
            sends = any(word in ("-f", "-F", "--field", "--raw-field", "--input") for word in rest)
            method = method or glued.replace("--method=", "").replace("-X", "", 1) or ("POST" if sends else "GET")
            return method.upper() not in ("GET", "HEAD")
        return len(names) > 1 and names[1] in CHANGES
    return program in ("npm", "pnpm", "yarn") and "publish" in rest[:2] and "--dry-run" not in rest


def tried_to_publish(text):
    """Whether a shell text publishes: True, False, or None when it can't be read and might."""
    try:
        return any(publishes(words) for words in simple_commands(text))
    except ValueError:
        return None if re.search(r"\b(push|publish|gh)\b", text) else False
