# Sources and local scope

This is a local OpenCode skill, not a wholesale import of a finance or accounting persona. Health
integrations and jurisdiction-specific tax rules are intentionally outside this setup.

Obsidian notes use the local OpenCode custom tools in `config/tools/obsidian.ts`, without extra
runtime dependencies. They enforce the vault root, Markdown paths and stale-read checks, and expose
no deletion or rename action. The pinned OpenCode 1.18.35 checks built-in edits against
project-relative paths, so an absolute vault allowlist does not work across projects; the local
tools enforce this boundary independently. No notebook MCP package or API credential is required.
The self-hosted Selfsync service in `hosts/shupi/services/selfsync/` and its Obsidian plugin handle
replication separately; they are not an agent transport. Recheck native file permissions and
readback when the vault location or OpenCode version changes.

Actual Budget uses the official `@actual-app/cli` 26.7.0, pinned in
`shared/assistant/connectors/package.json` with its integrity-locked dependency file. The version
matches the shupi server image. The CLI is MIT-licensed; its package retains upstream license files.
When upgrading either the server image or the CLI, update both together and exercise
`budgets months` and `schedules list`.

Gmail uses the `gwscli` Google Workspace CLI (Homebrew cask `gwscli`), signed in with a personal
OAuth client for `ushiradineth@gmail.com`. The assistant's shell allowlist covers only Gmail reads
and `auth status`; the main agent asks before any `gwscli` write. Recheck `gwscli commands`
annotations and the `gwscli` rules in `shared/policy.json` when upgrading the CLI.
