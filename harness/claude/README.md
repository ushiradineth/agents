# Claude Code with Jiyu

Run `claude` to start the managed Jiyu workflow. Home Manager writes the shared Jiyu guidance to
`~/.claude/CLAUDE.md`. That file is `shared/AGENTS.md`, `shared/instructions/shell.md`,
`shared/prompts/jiyu.md` and this harness's `instructions.md`, in that order. Claude Code loads it
at every start. Home Manager owns this file, so keep personal project notes in each project's own
`CLAUDE.md` rather than in `~/.claude/CLAUDE.md`.

Shared skills are linked one directory at a time under `~/.claude/skills`. Use them with
`/skill-name` (for example, `/jiyu-mode`). Claude Code loads the workers from `~/.claude/agents`:

| Role                   | Claude Code agent |
| ---------------------- | ----------------- |
| Bounded implementation | `jiyu-general`    |
| Exploration            | `jiyu-explore`    |
| Review                 | `jiyu-reviewer`   |

`jiyu-explore` and `jiyu-reviewer` only have `Read`, `Grep` and `Glob`. `jiyu-general` can edit and
run commands, but it can't start agents. Use the built-in permission modes and prompts for the rest.

Most shared commands aren't installed as files. A skill with the same name already gives `/name`,
and that skill wins over a command file, so only commands without a skill are linked. `/init` is the
exception: the shared `init` command replaces Claude Code's own `/init`. The personal services don't
come over. The `assistant` command, its reader and its Obsidian tools stay in the managed Pi and
OpenCode `assistant`, for Actual Budget, Gmail, tax documents and Obsidian notes.

`settings.json` asks before each write to Gmail, Calendar, Drive, Docs, Sheets, Slides, Chat, Tasks
and the budget through `gwscli` or `opencode-assistant`. These are the `ask` rules generated from
`shared/policy.json`. Other shell rules, such as `rm` or `git push`, aren't added, so unattended
factory workers don't stop on them. The file has no allow rules, so Claude Code's own permission
mode still decides everything else.

When a prompt gives Claude a specific role, such as a factory worker, planner or reviewer, that role
takes precedence over the Jiyu contract. The contract still applies to authority, secrets and
unrelated changes.

Home Manager manages only the files it writes. Anything else in `~/.claude` stays, including
`synced/`, your sessions, login state and any other skill or command links you add by hand. Run
`claude --safe-mode` to start without CLAUDE.md, skills, custom commands and agents, hooks and MCP
servers. Use it when you need to check whether the managed setup is causing a problem.

The shell alias `claude` points to the managed Claude Code CLI, so Homebrew's older copy doesn't
take precedence. Changes to `shared/` or this harness reach a machine only after `nix-config`
updates its `agents` lock and the configuration is applied.
