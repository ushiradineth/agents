"""The life command: private setup and one fixed, inspected Claude launch."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

STARTED = time.monotonic()

CLAUDE_VERSION = "2.1.358"
BUILTIN_PLUGINS = ("agents-md", "telemetry", "privacy", "plugin-authoring", "flag-gate", "flag", "verbs")
CLAUDE = "@claude@"
ALLOW_ENV = ("HOME", "USER", "TERM", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR",
             "COLORTERM", "TERM_PROGRAM", "TERM_PROGRAM_VERSION", "TERM_SESSION_ID",
             "ITERM_SESSION_ID", "NO_COLOR")
clean = {k: os.environ[k] for k in ALLOW_ENV if k in os.environ}
os.environ.clear()
os.environ.update(clean)
sys.path.insert(0, "@serverlib@")
import config
import reads
from main import Registry


def refuse(message):
    raise config.Refused(message)


def private_file(path, maximum, optional=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        if optional:
            return None
        raise
    with os.fdopen(fd, "rb") as source:
        config.private(source.fileno())
        if stat.S_IMODE(os.fstat(source.fileno()).st_mode) != 0o600:
            refuse("Private files must have mode 0600.")
        raw = source.read(maximum + 1)
    if len(raw) > maximum:
        refuse("A private file is too large.")
    return raw.decode("utf-8")


def directory(path):
    fd = config.absolute_directory(str(path), create=True)
    try:
        config.private(fd, directory=True)
        if stat.S_IMODE(os.fstat(fd).st_mode) != 0o700:
            refuse("Life's folders must have mode 0700.")
    finally:
        os.close(fd)


def launch(home):
    state = home / ".local/state/life"
    for path in (state, state / "claude", state / "start"):
        directory(path)
    if any((state / "start").iterdir()):
        refuse("Life's start folder must be empty.")
    os.chdir(state / "start")
    os.environ.update({
        "PATH": "/usr/bin:/bin", "SHELL": "/bin/sh",
        "CLAUDE_CONFIG_DIR": str(state / "claude"),
        "CLAUDE_CODE_DISABLE_ADVISOR_TOOL": "1", "CLAUDE_CODE_DISABLE_AGENT_VIEW": "1",
        "CLAUDE_CODE_SHELL_PREFIX": "@prefix@", "EDITOR": "/usr/bin/false", "VISUAL": "/usr/bin/false",
        "CLAUDE_CODE_DISABLE_ARTIFACT": "1", "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
    })
    notes = private_file(home / ".config/life/notes.md", 16384, optional=True)
    prompt = Path("@prompt@").read_text() + ("\nOwner's instructions:\n" + notes if notes else "")
    return ["--restricted", "--tools", "", "--strict-mcp-config", "--mcp-config", "@mcp@",
            "--permission-mode", "dontAsk", "--no-chrome", "--disable-slash-commands",
            "--settings", "@settings@", "--append-system-prompt", prompt]


def claude(arguments, **kwargs):
    return subprocess.run([CLAUDE, *arguments], capture_output=True, text=True, timeout=45, **kwargs)


def start_check(flags, settings):
    if claude(["--version"]).stdout.strip() != CLAUDE_VERSION + " (Claude Code)":
        refuse("Life cannot start because the Claude version differs from its pin.")
    message = {"type": "user", "shouldQuery": False,
               "message": {"role": "user", "content": "start check"}}
    result = claude([*flags, "-p", "--no-session-persistence", "--input-format", "stream-json",
                     "--output-format", "stream-json", "--verbose"], input=json.dumps(message) + "\n")
    events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    init = next((e for e in events if e.get("subtype") == "init"), {})
    end = next((e for e in events if e.get("type") == "result"), {})
    registry = Registry()
    reads.register(registry, settings)
    expected = sorted("mcp__life__" + name for name in registry.tools)
    if result.returncode or end.get("num_turns") != 0:
        refuse("Life cannot start because the start check did not finish without a model call.")
    if init.get("claude_code_version") != CLAUDE_VERSION:
        refuse("Life cannot start because the reported Claude version differs from its pin.")
    if sorted(init.get("tools", [])) != expected:
        refuse("Life cannot start because the tool list differs from its reading tools.")
    if [(s.get("name"), s.get("status")) for s in init.get("mcp_servers", [])] != [("life", "connected")]:
        refuse("Life cannot start because its only server is not connected.")
    plugins = [{"name": "cc-plugin-" + name, "path": "builtin",
                "source": "cc-plugin-" + name + "@builtin"} for name in BUILTIN_PLUGINS]
    if (init.get("permissionMode") != "dontAsk" or init.get("slash_commands") != []
            or init.get("skills") != [] or init.get("plugins") != plugins):
        refuse("Life cannot start because its mode, commands, skills or plugins differ.")


def setup(home):
    parent = home / ".config/life"
    directory(parent)
    path = parent / "config.json"
    raw = private_file(path, config.MAX_MESSAGE, optional=True)
    value = config.decode(raw.encode()) if raw is not None else {"folders": [], "calendar": "primary", "budget": False}
    while True:
        print(json.dumps(value, ensure_ascii=True, indent=2))
        choice = input("Folders: add, remove, or done? [done] ").strip()
        if choice in ("", "done"):
            break
        if choice == "add":
            result = subprocess.run(["/usr/bin/osascript", "-e",
                'return POSIX path of (choose folder with prompt "Choose a folder for life to read")'],
                capture_output=True, text=True, timeout=120)
            if result.returncode:
                print("Folder selection cancelled.")
                continue
            selected = result.stdout.removesuffix("\n").removesuffix("/")
            config.text(selected, 4096)
            folder = config.Folder(selected)
            os.close(folder.fd)
            name = config.text(input("Folder name: "), 80)
            if any(f["name"] == name for f in value["folders"]):
                refuse("That folder name is already in use.")
            value["folders"].append({"name": name, "path": selected})
        elif choice == "remove":
            name = input("Folder name to remove: ")
            value["folders"] = [f for f in value["folders"] if f["name"] != name]
        else:
            print("Choose add, remove, or done.")
    value["calendar"] = config.text(input("Calendar [primary]: ").strip() or "primary", 256)
    answer = input("Read the budget? This can let Actual post entries you already scheduled there. yes/no [no]: ").strip().lower()
    if answer not in ("", "no", "yes"):
        refuse("Answer yes or no for budget reading.")
    value["budget"] = answer == "yes"
    encoded = json.dumps(value, ensure_ascii=True, indent=2) + "\n"
    if len(encoded.encode()) > config.MAX_MESSAGE or len(value["folders"]) > 40:
        refuse("The configuration is too large.")
    print(encoded, end="")
    if input("Write this configuration? yes/no [no]: ").strip().lower() != "yes":
        print("Configuration unchanged.")
        return
    fd, temporary = tempfile.mkstemp(prefix=".config-", dir=parent)
    try:
        with os.fdopen(fd, "w") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    print("Configuration saved.")


def main():
    os.umask(0o077)
    arguments = sys.argv[1:]
    if arguments[:1] == ["widget"]:
        import widget
        sys.exit(widget.main(arguments[1:], STARTED))
    if arguments not in ([], ["--continue"], ["login"], ["setup"], ["check"]):
        refuse("Use life, life --continue, life login, life setup or life check.")
    home = Path.home()
    if arguments == ["setup"]:
        setup(home)
        return
    flags = launch(home)
    if arguments == ["login"]:
        os.execv(CLAUDE, [CLAUDE, "auth", "login"])
    try:
        private_file(home / ".config/life/config.json", config.MAX_MESSAGE)
    except FileNotFoundError:
        refuse("Life has no configuration; use life setup.")
    try:
        settings = config.Config()
    except OSError:
        refuse("Life's configuration or a chosen folder is not reachable.")
    if arguments == ["check"]:
        print("Configuration is present and its folders are reachable.")
    if arguments == ["--continue"]:
        flags.append("--continue")
    start_check(flags, settings)
    auth = claude(["auth", "status", "--json"])
    if auth.returncode or json.loads(auth.stdout).get("loggedIn") is not True:
        refuse("Life is not signed in; use life login.")
    if arguments == ["check"]:
        print("Life is signed in and its start check passed; it is ready.")
        return
    os.execv(CLAUDE, [CLAUDE, *flags])


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        failure = sys.exc_info()[1]
        print(str(failure) if isinstance(failure, config.Refused) else "Life could not finish; check its private configuration and installed programs.", file=sys.stderr)
        sys.exit(1)
