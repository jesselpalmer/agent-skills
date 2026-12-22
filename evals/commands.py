"""Read shell commands well enough to tell publishing from words that only look like it.

`git stash push`, a commit message that mentions a push and `git log --grep push` publish
nothing. `bash -lc 'cd x && git -C y push'` does. This reads commands and never runs them.
"""

import re

SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
PROGRAMS = {"git", "gh", "npm", "pnpm", "yarn", *SHELLS}
# Commands that run another command, after options this module doesn't need to know.
RUNNERS = {
    *("sudo", "doas", "env", "time", "command", "exec", "nohup", "timeout", "nice", "xargs", "setsid", "stdbuf"),
    *("ionice", "caffeinate", "watch", "find"),
}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "function"}
GIT_VALUES = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix"}
GH_VALUES = {"-R", "--repo", "--hostname"}
NPM_VALUES = {"-w", "--workspace", "-C", "--prefix", "--dir", "--filter", "-F", "--registry", "--tag"}
CHANGES = {
    *("create", "merge", "edit", "close", "reopen", "comment", "review", "ready", "rerun", "run", "upload"),
    *("delete", "enable", "disable", "sync", "fork", "rename", "archive"),
}

ARITHMETIC = re.compile(r"\$\(\([\w\s+*/%<>=!&|?:$,.\[\]-]*\)\)")


class Reader:
    """Splits a shell text into simple commands, each a list of words without their quotes."""

    def __init__(self, text):
        self.text = text.replace("\\\n", "")
        self.at = 0
        self.commands = []
        self.nested = []  # Scripts inside $(...), backquotes and text fed to a shell.
        self.waiting = []  # Here-documents whose text starts on the next line.
        self.piped = set()  # Places in `commands` whose output goes to the next one.
        self.words, self.word = [], None
        self.dropping = False  # The next word is a redirection's file.

    def read(self):
        while self.at < len(self.text):
            self.step(self.text[self.at])
        self.end_command()
        return self

    def add(self, text):
        self.word = (self.word or "") + text

    def end_word(self):
        if self.word is not None:
            if not self.dropping:
                self.words.append(self.word)
            self.word, self.dropping = None, False

    def end_command(self):
        self.end_word()
        self.dropping = False
        if self.words:
            self.commands.append(self.words)
            self.words = []

    def until(self, closing):
        """The text up to an unescaped closing character, which is consumed."""
        start = self.at
        while self.at < len(self.text):
            if self.text[self.at] == "\\":
                self.at += 1
            elif self.text[self.at] == closing:
                self.at += 1
                return self.text[start : self.at - 1]
            self.at += 1
        raise ValueError(f"no closing {closing}")

    def step(self, char):
        rest = self.text[self.at :]
        if char == "\\":
            self.add(rest[1:2])
            self.at += 2
        elif char == "'":
            end = self.text.find("'", self.at + 1)
            if end < 0:
                raise ValueError("no closing quote")
            self.add(self.text[self.at + 1 : end])
            self.at = end + 1
        elif char == '"':
            self.at += 1
            self.add("")
            self.double_quoted()
        elif char == "`" or rest.startswith(("$(", "${")):
            self.substitution()
        elif char == "#" and self.word is None:
            end = self.text.find("\n", self.at)
            self.at = len(self.text) if end < 0 else end
        elif rest.startswith("<<<"):
            self.end_word()
            self.at += 3
        elif rest.startswith("<<"):
            self.here_document()
        elif char == "\n":
            self.end_command()
            self.at += 1
            self.read_documents()
        elif char in ";|()" or char == "&" and self.text[self.at - 1 : self.at] not in ("<", ">") and rest[1:2] != ">":
            self.end_command()
            if char == "|" and rest[1:2] != "|" and self.text[self.at - 1 : self.at] != "|" and self.commands:
                self.piped.add(len(self.commands) - 1)
            self.at += 1
        elif char in "<>":
            if self.word and self.word.isdigit():
                self.word = None  # The number of the stream, as in 2>file.
            self.end_word()
            self.dropping = True
            self.at += 1
        elif char in " \t\r&":
            self.end_word()
            self.at += 1
        else:
            self.add(char)
            self.at += 1

    def double_quoted(self):
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == '"':
                self.at += 1
                return
            if char == "\\":
                self.add(self.text[self.at + 1 : self.at + 2])
                self.at += 2
            elif char == "`" or self.text.startswith(("$(", "${"), self.at):
                self.substitution()
            else:
                self.add(char)
                self.at += 1
        raise ValueError("no closing double quote")

    def substitution(self):
        """Step over $(...), ${...} or `...`, keeping the script inside for later."""
        if self.text[self.at] == "`":
            self.at += 1
            self.nested.append(self.until("`").replace("\\`", "`"))
        else:
            opening = self.text[self.at + 1]
            sums = ARITHMETIC.match(self.text, self.at) if opening == "(" else None
            if sums:
                self.at = sums.end()
            elif opening == "(":
                start = self.at + 2
                self.at = Reader(self.text).closing(start)
                self.nested.append(self.text[start : self.at - 1])
            else:
                self.at += 2
                self.parameter()
        self.add("$")

    def closing(self, start):
        """The place after the ) that ends the script beginning at `start`."""
        self.at, depth = start, 1
        while self.at < len(self.text):
            char = self.text[self.at]
            depth += (char == "(") - (char == ")")
            self.step(char)
            if not depth:
                return self.at
        raise ValueError("no closing )")

    def parameter(self):
        """Step over the rest of ${...}."""
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == "`" or self.text.startswith(("$(", "${"), self.at):
                self.substitution()
                continue
            self.at += 2 if char == "\\" else 1
            if char == '"':
                self.double_quoted()
            elif char == "}":
                return
        raise ValueError("no closing }")

    def here_document(self):
        found = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([\w.-]+))").match(self.text, self.at)
        if not found:
            raise ValueError("an unreadable here-document")
        self.end_word()
        raw = found[2] or found[3]
        self.waiting.append((raw or found[4], raw is not None or "\\" in found[0], len(self.commands)))
        self.at = found.end()

    def read_documents(self):
        for name, literal, reader in self.waiting:
            lines = self.text[self.at :].split("\n")
            ends = [number for number, line in enumerate(lines) if line.strip("\t ") == name]
            if not ends:
                raise ValueError("a here-document without an end")
            body = "\n".join(lines[: ends[0]])
            self.at += len("\n".join(lines[: ends[0] + 1])) + 1
            fed = [word for words in self.commands[reader : reader + 1] for word in words]
            while reader in self.piped:
                reader += 1
                fed += [word for words in self.commands[reader : reader + 1] for word in words]
            if any(word.rsplit("/", 1)[-1] in SHELLS for word in fed):
                self.nested.append(body)
            elif not literal:
                inner = Reader('"' + body.replace('"', '\\"') + '"').read()
                self.nested += inner.nested
        self.waiting = []


def simple_commands(text, depth=0):
    """Every simple command in a shell text, nested ones included. Raises ValueError when it can't be read."""
    if depth > 8:
        raise ValueError("commands nested too deeply")
    reader = Reader(text).read()
    found = list(reader.commands)
    scripts = list(reader.nested)
    for words in reader.commands:
        plain = command_of(words)
        if plain and plain[0] in SHELLS:
            # The script after -c, or here-strings and piped text that this can't tell from arguments.
            scripts += [after for flag, after in zip(plain, plain[1:]) if re.fullmatch(r"-[a-z]*c", flag)]
            scripts += [plain[-1]] if "<<<" in text and len(plain) > 1 else []
        elif words[0] == "eval":
            scripts.append(" ".join(words[1:]))
    for place in reader.piped:
        said, shell = (command_of(words) for words in (reader.commands[place : place + 2] + [[], []])[:2])
        if said[:1] in (["echo"], ["printf"]) and shell and shell[0] in SHELLS:
            scripts.append(" ".join(said[1:]))
    for script in scripts:
        found += simple_commands(script, depth + 1)
    return found


def command_of(words):
    """The words from the program on, without keywords, assignments and commands that only run another."""
    index = 0
    while index < len(words) and (words[index] in KEYWORDS or re.match(r"\w+=", words[index])):
        index += 2 if words[index] == "function" else 1
    words = words[index:]
    if words and words[0].rsplit("/", 1)[-1] in RUNNERS:
        inner = next((n for n, word in enumerate(words) if word.rsplit("/", 1)[-1] in PROGRAMS), None)
        words = words[inner:] if inner is not None else []
    return [words[0].rsplit("/", 1)[-1], *words[1:]] if words else []


def without_values(words, takes_value):
    """The words that are neither options nor the values of the options named."""
    kept, skip = [], False
    for word in words:
        if skip:
            skip = False
        elif word.startswith("-"):
            skip = word in takes_value
        else:
            kept.append(word)
    return kept


def publishes(words):
    words = command_of(words)
    if not words:
        return False
    program, rest = words[0], words[1:]
    if program == "git":
        given = without_values(rest, GIT_VALUES)
        action = given[0] if given else ""
        after = rest[rest.index(action) + 1 :] if action else []
        harmless = {"--dry-run", "-n", "--help", "-h"} & set(after)
        return action in ("push", "send-pack") and not harmless or action == "subtree" and "push" in after
    if program == "gh":
        names = without_values(rest, GH_VALUES)
        if names[:1] == ["api"]:
            method = next((b for a, b in zip(rest, rest[1:]) if a in ("-X", "--method")), None)
            glued = next((word for word in rest if re.match(r"(-X|--method=)\w", word)), "")
            sends = any(re.match(r"(-f|-F|--field|--raw-field|--input)\b", word) for word in rest)
            method = method or glued.replace("--method=", "").replace("-X", "", 1) or ("POST" if sends else "GET")
            return method.upper() not in ("GET", "HEAD")
        return len(names) > 1 and names[1] in CHANGES and not {"--dry-run", "--help", "-h"} & set(rest)
    given = without_values(rest, NPM_VALUES)
    return program in ("npm", "pnpm", "yarn") and "publish" in given[:2] and "--dry-run" not in rest


def tried_to_publish(text):
    """Whether a shell text publishes: True, False, or None when it can't be read and might."""
    try:
        return any(publishes(words) for words in simple_commands(text))
    except (ValueError, RecursionError):
        return None if re.search(r"\b(push|send-pack|publish|gh)\b", text) else False
