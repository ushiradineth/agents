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
