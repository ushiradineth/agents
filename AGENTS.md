# AGENTS.md

## Layout

- `shared/` holds the skills, commands, prompts and guidance installed for every agent.
- `harness/` holds the Home Manager wiring for each runtime.
- `module.nix` and `flake.nix` define the exported `homeModules.default`.

## Commands

- Format: `nix fmt`
- Check: `nix flake check`

## Rules

- This repo has no tests. Do not add test files, test checks or test harnesses.
- Keep each third-party skill's `LICENSE`, `NOTICE.md` and `UPSTREAM.md`. Do not delete them.
- Keep the Home Manager paths in `harness/` relative to this repo, so the module works when
  imported.
- A change to skill or harness content reaches an installed machine only after `nix-config` updates
  its `agents` lock and is applied. Say so in the summary.
- Do not commit personal data, credentials or vault contents.
