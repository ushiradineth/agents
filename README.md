# Agents

Agent skills, prompts, commands and harness wiring for Home Manager. Consumed as a flake input by
`nix-config`, which installs them for OpenCode, Codex, Pi and Claude Code.

## Layout

- `shared/` — skills, commands, prompts, instructions, `AGENTS.md`, policy, models, the Obsidian
  tool and the personal assistant connectors.
- `harness/` — Home Manager modules for each agent runtime.
- `lib/pnpm.nix` — activation helper for global pnpm packages.
- `module.nix` — the Home Manager module that `homeModules.default` exports.

## Using the module

```nix
agents.homeModules.default
```

Options under `programs.jiyu`:

- `firecrawl.enable` — expose the local Firecrawl MCP server to OpenCode.
- `managedInstalls.enable` — run global pnpm installs during activation.
- `claude.statusLineCommand` — command for Claude Code's status line; `null` leaves it unset.

The module also expects `llm-agents` and `agentsUnstable` package sets, which it provides itself.

## Licences

Skills keep their own licences. Each third-party skill carries its `LICENSE`, and `UPSTREAM.md`
records its source and revision. Skills without those files are locally authored. Do not treat the
repository as one licensed work.

## Checks

`nix fmt` formats the repository. `nix flake check` runs the formatting check. There are no tests in
this repo.

## Life (macOS)

`life` is a separate Claude session with only the eight reading tools in `harness/life/server`: mail
search/read, calendar read, Drive search/read, local file list/read and optional budget read. It
cannot send, draft, change, delete, pay, share, browse or read mail attachments. PDF scans use
English OCR and can have errors; cloud-only files need downloading. Reading a budget can let Actual
post entries the owner already scheduled there. Content read in that session goes to Anthropic.
Other programs running as the same macOS user remain outside these limits.

Enable `programs.jiyu.life.enable = true`. It defaults to false and installs only `life`. Set
`programs.jiyu.life.gwscliPath` to the absolute installed executable path: nix-config currently
installs the Homebrew `gwscli` cask, so on Apple Silicon set it to `/opt/homebrew/bin/gwscli`.
Claude defaults to `programs.claude-code.package`, which this module already selects from
`llm-agents`; `programs.jiyu.life.claudePackage` can explicitly select that same package. Neither
executable is looked up on PATH. A standalone build uses
`pkgs.callPackage ./harness/life/package.nix { inherit claudePackage gwscliPath; }`. No approval
package is needed.

- `life setup` chooses readable folders, calendar and budget access, then asks before saving.
- `life login` runs Claude's own sign-in in the separate life config folder.
- `life check` checks sign-in, private configuration, folder reachability and the launch contract,
  without opening mail or files or calling a model.
- `life` starts; `life --continue` resumes with the same protections.

`life widget today` prints one JSON line with up to five remaining calendar events today, including
all-day events and events under way. It uses no model and sends nothing to Anthropic.
`life widget today|money --sample` shows made-up data; `--sample=off|login|offline|failed` shows a
sample error. Money is not connected yet: `life widget money` returns `off`. Other arguments are
refused.

Use `life` as the terminal's own command. From an existing shell, use `exec life` (or
`exec life --continue`) so suspending Claude cannot return to that shell.

Configuration is `~/.config/life/config.json`; optional owner instructions are
`~/.config/life/notes.md` (UTF-8, at most 16 KiB). Both must have mode 0600. State, Claude sign-in
and transcripts live under `~/.local/state/life/` in mode 0700 folders. Keep these private files out
of Git. Folder names with quotes or emoji work; control characters, including newlines, are refused.
The start folder must stay empty.

The one version pin is `CLAUDE_VERSION` in `harness/life/launch.py`. An update refuses to start
until that line is deliberately changed. Before changing it, use a scratch HOME, fake Google and
Actual executables and a local fake Messages API. Run the exact packaged flags interactively and
inspect the outgoing tools: only the server's eight reading tools, `DeferredToolPlaceholder` and (on
non-Haiku models) `EndConversation` may appear. Repeat after continuing and switching modes;
exercise shell/paste, file attachment, editor, agents view, suspend and background shortcuts. Check
hostile project/user settings and inherited secrets have no effect. Repeat every start-check refusal
and confirm the zero-turn check makes no API request. `init` alone misses some tools, so it is
insufficient evidence for an update. Remove raw API bodies afterwards. Only the owner can prove a
fresh life sign-in and real account access; never copy their credentials into a probe.

The start check also compares the pinned release's exact bundled plugin list in `launch.py`; review
that list alongside the version and repeat the interactive proof before accepting changes.

Changes reach an installed machine only after nix-config updates its `agents` lock and is applied.
