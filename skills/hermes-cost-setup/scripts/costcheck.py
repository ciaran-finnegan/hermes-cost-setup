#!/usr/bin/env python3
"""costcheck: read-only status checks and a redacted problem report for hermes-cost-setup.

This script changes nothing. It runs a handful of ``hermes`` and ``claude`` status commands and
prints where the cost setup stands and what the next step is.

    python3 costcheck.py              where the setup stands, and the next step
    python3 costcheck.py --json       the same, as JSON
    python3 costcheck.py --report     a report that is safe to post in a public issue
    python3 costcheck.py --issue-url --title "..." [--notes-file FILE]
                                      a pre-filled "new issue" link carrying that report
    python3 costcheck.py --scrub      redact text read from standard input

Privacy: the report is built from an allow-list (versions, provider and model names, a few
settings) and every line passes through scrub(), which removes home paths, user and host names,
email addresses, keys, tokens, IP addresses and long identifiers. It never reads chat history,
credential files or the contents of config files. It never runs a model turn.

Standard library only. Works on Python 3.8 and newer, on Linux, macOS and Windows.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

VERSION = "0.1.0"
REPO = "ciaran-finnegan/hermes-cost-setup"
PROVIDER = "claude-subscription-directsdk-experimental"
PROVIDER_PLUGIN = "claude-subscription-directsdk"
BUDGET_PLUGIN = "cost-sentinel"
#: Model-name fragments that mark a model as premium. They are fine for one hard question and
#: wrong as a default, an auxiliary model or a fallback.
PREMIUM_MARKERS = ("opus", "fable", "mythos")
#: Auxiliary slots the skill leaves alone (see SKILL.md, step 7).
AUX_LEAVE_ALONE = ("vision", "moa_reference", "moa_aggregator")
#: The Claude Code CLI version the plugin needs for the `haiku` alias (its README).
MIN_CLAUDE = (2, 1, 293)
ISSUE_BODY_LIMIT = 6000

OK, TODO, WARN, FAIL, INFO = "ok", "todo", "warn", "fail", "info"


# --------------------------------------------------------------------------------------------
# Redaction
# --------------------------------------------------------------------------------------------

_SECRET_PATTERNS = [
    # provider keys and tokens with a recognisable prefix
    r"sk-[A-Za-z0-9_\-]{8,}",
    r"gh[pousr]_[A-Za-z0-9]{20,}",
    r"github_pat_[A-Za-z0-9_]{20,}",
    r"xox[abprs]-[A-Za-z0-9\-]{10,}",
    r"AKIA[0-9A-Z]{16}",
    r"AIza[0-9A-Za-z_\-]{20,}",
    r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}",
]
_SECRET_RE = re.compile("|".join("(?:%s)" % p for p in _SECRET_PATTERNS))
_BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}")
_KEYVALUE_RE = re.compile(
    r"(?i)\b([A-Za-z0-9_\-]*(?:api[_\-]?key|apikey|token|secret|password|passwd|authorization)[A-Za-z0-9_\-]*)"
    r"(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_URL_USERINFO_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)[^/\s@]+@")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_UNIX_HOME_RE = re.compile(r"/(home|Users)/[^/\s\"'`:]+")
_WIN_HOME_RE = re.compile(r"(?i)\b([a-z]):[\\/]+Users[\\/]+[^\\/\s\"'`:]+")
_LONG_TOKEN_RE = re.compile(r"[A-Za-z0-9_\-+/=]{32,}")
_SAFE_IPS = ("127.0.0.1", "0.0.0.0")


def _home_variants():
    """Spellings of this machine's home directory, longest first."""
    seen = []
    for candidate in (os.path.expanduser("~"), str(Path.home())):
        for form in (candidate, os.path.realpath(candidate) if candidate else ""):
            if form and len(form) > 3 and form not in seen:
                seen.append(form)
                swapped = form.replace("\\", "/")
                if swapped not in seen:
                    seen.append(swapped)
    return sorted(seen, key=len, reverse=True)


def _hostnames():
    names = []
    try:
        full = socket.gethostname()
    except OSError:
        full = ""
    for name in (full, full.split(".")[0]):
        if len(name) >= 4 and name.lower() not in ("localhost", "local") and name not in names:
            names.append(name)
    return names


def _long_token(match):
    """Redact a long run only when it looks like a secret: it mixes letters and digits."""
    text = match.group(0)
    if re.search(r"[A-Za-z]", text) and re.search(r"\d", text):
        return "<redacted>"
    return text


def _ipv4(match):
    text = match.group(0)
    if text in _SAFE_IPS:
        return text
    try:
        if all(0 <= int(part) <= 255 for part in text.split(".")):
            return "<ip>"
    except ValueError:
        pass
    return text


def scrub(text, homes=None, hosts=None):
    """Return ``text`` with personal details and secrets removed.

    ``homes`` and ``hosts`` default to this machine's own; tests pass fixed values.
    """
    if not text:
        return ""
    out = str(text)
    for home in (_home_variants() if homes is None else homes):
        out = out.replace(home, "~")
    out = _UNIX_HOME_RE.sub(lambda m: "/%s/<user>" % m.group(1), out)
    out = _WIN_HOME_RE.sub(lambda m: "%s:\\Users\\<user>" % m.group(1), out)
    out = _URL_USERINFO_RE.sub(lambda m: m.group(1) + "<redacted>@", out)
    out = _SECRET_RE.sub("<redacted>", out)
    out = _BEARER_RE.sub(lambda m: m.group(1) + " <redacted>", out)
    out = _KEYVALUE_RE.sub(lambda m: m.group(1) + m.group(2) + "<redacted>", out)
    out = _EMAIL_RE.sub("<email>", out)
    out = _UUID_RE.sub("<id>", out)
    out = _IPV4_RE.sub(_ipv4, out)
    out = _LONG_TOKEN_RE.sub(_long_token, out)
    for host in (_hostnames() if hosts is None else hosts):
        out = re.sub(r"(?<![A-Za-z0-9_\-])%s(?![A-Za-z0-9_\-])" % re.escape(host), "<host>", out)
    return out


def public_name(value):
    """A provider or model name as it may appear in a public report, or a placeholder."""
    text = scrub(str(value or "")).strip()
    if not text:
        return "(not set)"
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]\-]{0,79}", text):
        return text
    return "(hidden: unusual name)"


# --------------------------------------------------------------------------------------------
# Running commands
# --------------------------------------------------------------------------------------------

def run(cmd, timeout=90):
    """Run a status command with no input; return (exit code, combined output).

    The command list is fixed in this file: `hermes` and `claude` status calls only. No shell is used.
    """
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
        )
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 126, ""
    return proc.returncode, proc.stdout.decode("utf-8", errors="replace")


def find_command(name, extra_dirs=()):
    found = shutil.which(name)
    if found:
        return found
    suffixes = ("", ".exe", ".cmd") if os.name == "nt" else ("",)
    for folder in extra_dirs:
        for suffix in suffixes:
            candidate = Path(os.path.expanduser(folder)) / (name + suffix)
            if candidate.is_file():
                return str(candidate)
    return None


def parse_json_output(text):
    """Parse the JSON a `hermes config get … --json` call printed; None when there is none."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line[:1] in "{[\"-0123456789tfn":
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None


def parse_version(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(part) for part in match.groups()) if match else None


def version_line(text):
    """The line of `hermes --version` that names the version (warnings can come before it)."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    for line in lines:
        if line.lower().startswith("hermes"):
            return line
    return lines[0] if lines else ""


def parse_cost_status(text):
    """Read cost-sentinel's `/cost` status. Returns (state, has_limit) where state is one of
    'limit', 'unlimited', 'unknown'."""
    if not text:
        return "unknown", False
    first = text.strip().splitlines()[0] if text.strip() else ""
    if re.search(r"\bof \$\s*[0-9]", first):
        return "limit", True
    if "limit: unlimited" in text:
        return "unlimited", False
    return "unknown", False


# --------------------------------------------------------------------------------------------
# Collecting facts (read-only)
# --------------------------------------------------------------------------------------------

_CLAUDE_DIRS = ("~/.local/bin", "~/.claude/local", "~/bin", "~/.npm-global/bin", "~/.bun/bin",
                "~/.volta/bin", "/opt/homebrew/bin", "/usr/local/bin")


def collect(with_cost=True):
    """Gather the facts the checks need. Nothing here writes anything or runs a model turn."""
    facts = {"hermes": None, "claude": None}
    hermes = find_command("hermes", ("~/.local/bin",))
    facts["hermes"] = hermes
    if hermes:
        code, out = run([hermes, "--version"])
        facts["hermes_version_line"] = version_line(out) if code == 0 else ""

        def config_get(key):
            code, out = run([hermes, "config", "get", key, "--json"])
            return parse_json_output(out) if code == 0 else None

        code, out = run([hermes, "config", "path"])
        path_line = (out.strip().splitlines() or [""])[-1] if code == 0 else ""
        home = Path(path_line).parent if path_line else None
        facts["hermes_home_found"] = bool(home and home.is_dir())
        facts["model"] = config_get("model")
        facts["auxiliary"] = config_get("auxiliary")
        facts["fallback"] = config_get("fallback_providers")
        facts["plugins_enabled"] = config_get("plugins.enabled")
        prefix = "plugins.entries.%s.settings." % PROVIDER
        facts["extra_usage"] = config_get(prefix + "extra_usage")
        facts["extra_usage_reserve_percent"] = config_get(prefix + "extra_usage_reserve_percent")
        facts["max_turns"] = config_get("agent.max_turns")
        facts["threshold_tokens"] = config_get("compression.threshold_tokens")
        if home and home.is_dir():
            facts["provider_plugin_installed"] = (home / "plugins" / PROVIDER).is_dir()
            facts["budget_plugin_installed"] = (home / "plugins" / BUDGET_PLUGIN).is_dir()
            snapshots = home / "state-snapshots"
            facts["backup_found"] = snapshots.is_dir() and any(
                "before-cost-setup" in entry.name for entry in snapshots.iterdir())
        code, out = run([hermes, "auth", "status", PROVIDER])
        facts["hermes_auth_status_line"] = (out.strip().splitlines() or [""])[0]
        enabled = facts.get("plugins_enabled") or []
        if isinstance(enabled, list) and BUDGET_PLUGIN in enabled:
            if with_cost:
                code, out = run([hermes, "-z", "/cost"], timeout=120)
                facts["cost_state"], facts["cost_has_limit"] = parse_cost_status(out if code == 0 else "")
            else:
                facts["cost_state"] = "skipped"
    claude = find_command("claude", _CLAUDE_DIRS)
    facts["claude"] = claude
    if claude:
        code, out = run([claude, "--version"], timeout=60)
        facts["claude_version"] = parse_version(out)
        code, out = run([claude, "auth", "status"], timeout=60)
        status = parse_json_output(out)
        if isinstance(status, dict) and "loggedIn" in status:
            # Only this one flag is kept. The rest of the answer can name the account.
            facts["claude_logged_in"] = bool(status.get("loggedIn"))
        else:
            facts["claude_logged_in"] = (code == 0) if code in (0, 1) else None
    return facts


# --------------------------------------------------------------------------------------------
# Turning facts into checks (pure; unit-tested)
# --------------------------------------------------------------------------------------------

def _check(ident, status, title, detail="", action=""):
    return {"id": ident, "status": status, "title": title, "detail": detail, "action": action}


def _is_premium(model):
    name = str(model or "").lower()
    return any(marker in name for marker in PREMIUM_MARKERS)


def aux_tasks(auxiliary):
    """The auxiliary entries that are tasks: mappings that carry a provider or a model."""
    if not isinstance(auxiliary, dict):
        return {}
    return {name: value for name, value in auxiliary.items()
            if isinstance(value, dict) and ("provider" in value or "model" in value)}


def evaluate(facts):
    """Return the list of checks for a set of collected facts."""
    checks = []
    if not facts.get("hermes"):
        checks.append(_check("hermes", FAIL, "Hermes command", "not found on PATH",
                             "Run this script from the same terminal environment Hermes uses."))
        return checks
    checks.append(_check("hermes", OK, "Hermes command", facts.get("hermes_version_line") or "found"))

    checks.append(_check(
        "backup", OK if facts.get("backup_found") else TODO, "Backup before changes",
        "snapshot 'before-cost-setup' found" if facts.get("backup_found") else "no 'before-cost-setup' snapshot found",
        "" if facts.get("backup_found") else "Step 1: hermes backup --quick --label before-cost-setup"))

    installed = facts.get("provider_plugin_installed")
    checks.append(_check(
        "plugin", OK if installed else TODO, "Claude subscription plugin",
        "installed" if installed else "not installed",
        "" if installed else "Step 2: hermes plugins install %s" % PROVIDER_PLUGIN))

    if not facts.get("claude"):
        checks.append(_check("claude_cli", TODO, "Claude Code CLI", "not found",
                             "Step 3: `hermes auth status %s` prints the install command." % PROVIDER))
    else:
        version = facts.get("claude_version")
        label = ".".join(str(part) for part in version) if version else "version unknown"
        if version and version < MIN_CLAUDE:
            checks.append(_check("claude_cli", WARN, "Claude Code CLI", "%s is older than %s" % (
                label, ".".join(str(part) for part in MIN_CLAUDE)), "Step 3: run `claude update`."))
        else:
            checks.append(_check("claude_cli", OK, "Claude Code CLI", label))
        logged_in = facts.get("claude_logged_in")
        if logged_in:
            checks.append(_check("claude_login", OK, "Claude sign-in", "signed in"))
        else:
            checks.append(_check(
                "claude_login", TODO, "Claude sign-in",
                "not signed in" if logged_in is False else "could not tell",
                "Step 3: the user runs `claude auth login` in their own terminal."))

    extra = facts.get("extra_usage")
    if extra == "stop":
        reserve = facts.get("extra_usage_reserve_percent")
        detail = "extra_usage = stop" + (", reserve at %s%%" % reserve if reserve not in (None, "") else ", no reserve percent")
        checks.append(_check("overage", OK if reserve not in (None, "") else TODO, "Paid overage stop", detail,
                             "" if reserve not in (None, "") else "Step 4: set extra_usage_reserve_percent to 95."))
    else:
        checks.append(_check("overage", TODO, "Paid overage stop",
                             "extra_usage = %s" % (public_name(extra) if extra else "not set (plugin default: notify)"),
                             "Step 4: set extra_usage to stop."))

    model = facts.get("model") if isinstance(facts.get("model"), dict) else {}
    provider, default = model.get("provider"), model.get("default")
    on_subscription = provider == PROVIDER
    if on_subscription and not _is_premium(default):
        checks.append(_check("main_model", OK, "Main model", "%s on the Claude subscription" % public_name(default)))
    elif on_subscription:
        checks.append(_check("main_model", WARN, "Main model",
                             "%s on the Claude subscription: a premium model as the default" % public_name(default),
                             "Step 6: switch the default to sonnet; keep premium models for single hard questions."))
    else:
        checks.append(_check("main_model", TODO, "Main model",
                             "%s on %s" % (public_name(default), public_name(provider)),
                             "Step 6: switch only after the Step 5 test turn has passed."))

    tasks = aux_tasks(facts.get("auxiliary"))
    if tasks:
        cheap, auto, other, premium = [], [], [], []
        for name, value in sorted(tasks.items()):
            if name in AUX_LEAVE_ALONE:
                continue
            task_provider = str(value.get("provider") or "auto")
            task_model = str(value.get("model") or "")
            if _is_premium(task_model):
                premium.append(name)
            elif task_provider == PROVIDER and "haiku" in task_model.lower():
                cheap.append(name)
            elif task_provider in ("auto", "main", "") and not task_model:
                auto.append(name)
            else:
                other.append(name)
        detail = "%d on Haiku via the subscription, %d on auto (follow the main model), %d elsewhere" % (
            len(cheap), len(auto), len(other) + len(premium))
        if premium:
            checks.append(_check("auxiliary", WARN, "Auxiliary models", detail + "; premium model on: " + ", ".join(premium),
                                 "Step 7: move these auxiliary tasks to haiku."))
        elif other:
            checks.append(_check("auxiliary", WARN, "Auxiliary models", detail + ": " + ", ".join(other),
                                 "Step 7: check how these are billed; move them to haiku on the subscription unless the user chose them."))
        elif auto:
            checks.append(_check("auxiliary", TODO, "Auxiliary models", detail,
                                 "Step 7: set these to haiku on the subscription provider."))
        else:
            checks.append(_check("auxiliary", OK, "Auxiliary models", detail))
    else:
        checks.append(_check("auxiliary", INFO, "Auxiliary models", "could not read the auxiliary settings"))

    fallback = facts.get("fallback")
    entries = [entry for entry in fallback if isinstance(entry, dict)] if isinstance(fallback, list) else []
    if not entries:
        checks.append(_check("fallback", OK, "Fallback chain", "empty: Hermes stops and waits at the plan limit"))
    else:
        premium = [entry for entry in entries if _is_premium(entry.get("model"))]
        listing = ", ".join("%s on %s" % (public_name(e.get("model")), public_name(e.get("provider"))) for e in entries)
        if premium:
            checks.append(_check("fallback", WARN, "Fallback chain", listing,
                                 "Step 8: a premium model is in the fallback chain; the user removes it with `hermes fallback remove`."))
        else:
            checks.append(_check("fallback", INFO, "Fallback chain", listing + " (confirm how each is billed)"))

    enabled = facts.get("plugins_enabled") if isinstance(facts.get("plugins_enabled"), list) else []
    if BUDGET_PLUGIN in enabled:
        state = facts.get("cost_state", "unknown")
        if state == "limit":
            checks.append(_check("budget", OK, "Daily budget (cost-sentinel)",
                                 "enabled, daily limit set (confirm the hard stop with the reply to /cost block)"))
        elif state == "unlimited":
            checks.append(_check("budget", TODO, "Daily budget (cost-sentinel)", "enabled, no daily limit",
                                 "Step 9: hermes -z \"/cost set <amount>\" then hermes -z \"/cost block\""))
        else:
            checks.append(_check("budget", INFO, "Daily budget (cost-sentinel)",
                                 "enabled; status not checked" if state == "skipped" else "enabled; could not read its status"))
    elif facts.get("budget_plugin_installed"):
        checks.append(_check("budget", TODO, "Daily budget (cost-sentinel)", "installed, not enabled",
                             "Step 9: hermes plugins enable %s" % BUDGET_PLUGIN))
    else:
        checks.append(_check("budget", TODO, "Daily budget (cost-sentinel)", "not installed",
                             "Step 9: hermes plugins install %s" % BUDGET_PLUGIN))

    max_turns = facts.get("max_turns")
    checks.append(_check(
        "max_turns", OK if max_turns else TODO, "Cap on steps per task",
        "agent.max_turns = %s" % max_turns if max_turns else "agent.max_turns not set (unlimited)",
        "" if max_turns else "Step 10: suggest a cap and ask before setting it."))
    return checks


def next_step(checks):
    for wanted in (FAIL, TODO, WARN):
        for check in checks:
            if check["status"] == wanted and check["action"]:
                return check["action"]
    return "Nothing outstanding. Finish with the summary in SKILL.md."


# --------------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------------

def render_text(checks):
    lines = ["hermes-cost-setup check %s (read-only: nothing was changed)" % VERSION, ""]
    for check in checks:
        lines.append("[%-4s] %s: %s" % (check["status"], check["title"], scrub(check["detail"])))
        if check["action"]:
            lines.append("       -> %s" % check["action"])
    lines += ["", "Next step: %s" % next_step(checks)]
    return "\n".join(lines)


def render_report(facts, checks, notes=""):
    """A Markdown report for a public issue. Allow-listed facts only; everything is scrubbed."""
    claude_version = facts.get("claude_version")
    lines = [
        "### Environment",
        "- costcheck: %s" % VERSION,
        "- OS: %s %s" % (platform.system() or "unknown", platform.machine() or ""),
        "- Python: %s" % platform.python_version(),
        "- Hermes: %s" % (scrub(facts.get("hermes_version_line")) or "not found"),
        "- Claude Code CLI: %s" % (".".join(str(p) for p in claude_version) if claude_version else
                                   ("found, version unknown" if facts.get("claude") else "not found")),
        "- Hermes says about the provider: %s" % (scrub(facts.get("hermes_auth_status_line")) or "(nothing)"),
        "",
        "### Checks",
        "| Check | Status | Detail |",
        "|---|---|---|",
    ]
    for check in checks:
        lines.append("| %s | %s | %s |" % (check["title"], check["status"], scrub(check["detail"]).replace("|", "/")))
    lines += ["", "### What happened", ""]
    lines.append(scrub(notes).strip() if notes and notes.strip() else
                 "_Which step, the exact command, what was expected and what happened instead._")
    lines += ["", "_Report built by costcheck %s from an allow-list of settings; personal details are removed "
                  "automatically and the user reviewed it before posting._" % VERSION]
    return "\n".join(lines)


def issue_url(title, body):
    body = body if len(body) <= ISSUE_BODY_LIMIT else body[:ISSUE_BODY_LIMIT] + "\n\n_(report shortened to fit a link)_"
    return "https://github.com/%s/issues/new?template=setup-problem.md&title=%s&body=%s" % (
        REPO, quote(scrub(title)[:120], safe=""), quote(body, safe=""))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only checks and a redacted report for hermes-cost-setup.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="print the checks as JSON")
    mode.add_argument("--report", action="store_true", help="print a redacted Markdown report for an issue")
    mode.add_argument("--issue-url", action="store_true", help="print a pre-filled new-issue link")
    mode.add_argument("--scrub", action="store_true", help="redact text read from standard input")
    mode.add_argument("--version", action="store_true", help="print this script's version")
    parser.add_argument("--title", default="Setup problem", help="issue title for --issue-url")
    parser.add_argument("--notes-file", help="a text file describing what happened; scrubbed and added to the report")
    parser.add_argument("--no-cost", action="store_true", help="do not ask cost-sentinel for its status")
    args = parser.parse_args(argv)

    if args.version:
        print(VERSION)
        return 0
    if args.scrub:
        sys.stdout.write(scrub(sys.stdin.read()))
        return 0

    facts = collect(with_cost=not args.no_cost)
    checks = evaluate(facts)
    if args.json:
        safe = [dict(check, detail=scrub(check["detail"])) for check in checks]
        print(json.dumps({"version": VERSION, "checks": safe, "next_step": next_step(checks)}, indent=2))
        return 0
    if args.report or args.issue_url:
        notes = ""
        if args.notes_file:
            try:
                notes = Path(args.notes_file).read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                print("Could not read the notes file: %s" % scrub(str(exc)), file=sys.stderr)
                return 2
        report = render_report(facts, checks, notes)
        if args.issue_url:
            print(issue_url(args.title, report))
        else:
            print(report)
        return 0
    print(render_text(checks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
