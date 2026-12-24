"""The environment each child process may see, built up from nothing.

A client gets how to start, how to reach the network and its own sign-in. It never gets the
other provider's key or anything else the runner happens to hold. Fake clients, probes and
version checks get no sign-in and no proxy at all. Nothing here changes `os.environ`, so
clients that run at the same time can't see each other's values.
"""

import base64
import os
from urllib.parse import quote, unquote

# How to start a program. USER and LOGNAME let a client find its own sign-in on macOS.
BASIC = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TERM", "TMPDIR", "SHELL", "USER", "LOGNAME")
PROXIES = ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy")
CERTIFICATES = ("SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "CODEX_CA_CERTIFICATE")
NETWORK = (*PROXIES, *CERTIFICATES)
# Each provider's sign-ins, best first, and the settings that say where to use them. A client gets one sign-in.
SIGN_INS = {
    "claude": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"),
    "codex": ("CODEX_API_KEY",),
}
SETTINGS = {"claude": ("ANTHROPIC_BASE_URL", "CLAUDE_CONFIG_DIR"), "codex": ("CODEX_HOME",)}
BINARIES = ("CLAUDE_BIN", "CODEX_BIN")


def chosen(names, source=None):
    source = os.environ if source is None else source
    return {name: source[name] for name in names if source.get(name)}


def sign_in(provider, source=None):
    """The one sign-in variable a provider would use, as {name: value}, or {} for a signed-in account."""
    return dict(list(chosen(SIGN_INS[provider], source).items())[:1])


def offline(home):
    """For a probe, a version check or a fake client: no sign-in, no proxy and a home of its own."""
    return {**chosen(("PATH", "LANG", "LC_ALL", "TMPDIR")), "HOME": str(home)}


def client(provider, home):
    """For a read-only run of a real client.

    With a key the client gets a fresh home, so it can't fall back to somebody's account. Without
    one, it signs in the way this person does, from their own home folder.
    """
    found = {**chosen((*BASIC, *NETWORK)), **sign_in(provider)}
    if sign_in(provider):
        # Where to send the key still matters. Where somebody's account is kept doesn't.
        return {**found, **chosen(name for name in SETTINGS[provider] if name.endswith("_URL")), "HOME": str(home)}
    return {**found, **chosen(SETTINGS[provider]), **chosen(("HOME",))}


def runner(needed, source):
    """For one of this repository's own runners, started from the workflow: the keys it needs and no others."""
    keys = {name: value for provider in needed for name, value in sign_in(provider, source).items()}
    settings = [name for provider in needed for name in SETTINGS[provider]]
    return {**chosen((*BASIC, "HOME", *NETWORK, *BINARIES, *settings), source), **keys}


def proxy_sign_ins(source=None):
    """The sign-in in each address of a proxy or a provider, in every form that a client may print it."""
    found = []
    addresses = [name for names in SETTINGS.values() for name in names if name.endswith("_URL")]
    for value in chosen((*PROXIES, *addresses), source).values():
        # Up to the last @, because a password may hold a slash or an @ that nobody escaped.
        rest = value.partition("//")[2] or value
        for end in (index for index, char in enumerate(rest) if char == "@"):
            whole = rest[:end]
            name, _, password = whole.partition(":")
            for part in (whole, password or name):  # A name without a password is a token.
                found += [part, unquote(part), quote(part, safe=""), quote(unquote(part), safe="")]
            pair = whole if password else f"{name}:"
            found += [base64.b64encode(text.encode()).decode() for text in (pair, unquote(pair))]
    return [value for value in dict.fromkeys(found) if value]


def every_secret(source=None):
    """Every known sign-in value here, for removing from whatever is printed or saved."""
    names = [name for names in SIGN_INS.values() for name in names]
    return sorted({*chosen(names, source).values(), *proxy_sign_ins(source)}, key=len, reverse=True)
