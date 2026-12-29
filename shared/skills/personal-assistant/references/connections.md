# Personal assistant connections

Run the installed helper in the user's own terminal:

```sh
opencode-assistant setup actualbudget
opencode-assistant status
```

Setup prompts hide passwords. They save mode-0600 JSON under
`${XDG_CONFIG_HOME:-~/.config}/opencode-assistant/` in a private directory. Do not print, attach,
commit or copy those files into a prompt. `status` checks configuration, not authentication or
budget access. Missing credentials do not authorize extracting browser sessions or modifying server
authentication. The helper uses the pinned Nix-packaged connector, without runtime package downloads
or a public MCP listener.

Actual Budget defaults to `https://ab.shupi.ushira.com`. Supply the server login password and the
personal budget's Sync ID from Actual Settings → Advanced. An encrypted budget also needs its
separate encryption password. The helper runs the pinned Actual CLI (`@actual-app/cli` 26.7.0,
matching the server image) as `opencode-assistant actual <args>`. It injects the saved credentials
as environment variables, so passwords never appear in command arguments. Connection, identity,
budget and data-directory options passed to `actual` are refused. The assistant may run only
`budgets months` and `schedules list`. The CLI keeps its local budget cache beneath
`${XDG_DATA_HOME:-~/.local/share}/opencode-assistant/actualbudget/cache`, outside project
directories. The CLI downloads a local copy for queries; server health alone does not prove access.

## Obsidian

The vault root is defined in `personal-assistant` and enforced by `tools/obsidian.ts` in the managed
OpenCode config. Obsidian currently registers `~/Documents/Obsidian Vault`. If the vault moves,
update the tool and skill rather than silently using a different folder. OpenCode permits
`obsidian_read`, `obsidian_create` and `obsidian_edit` only for `assistant` (and unrestricted
`sudo-jiyu`). There is no notebook MCP account or setup-helper command. Keep note writes in the
selected vault and follow the skill's read, edit and reread procedure. Obsidian's Selfsync plugin
owns replication; local note access does not need its credentials or a server connection.

## Gmail

Gmail uses the `gwscli` Google Workspace CLI on this Mac, signed in as `ushiradineth@gmail.com`. The
`assistant` agent may run only these read commands: `gwscli gmail search_threads`,
`gwscli gmail get_thread`, `gwscli gmail get_message`, `gwscli gmail list_labels`, and
`gwscli auth status`. Check flags with `gwscli gmail <command> --help`. Other `gwscli` commands are
denied for `assistant`; jiyu must confirm before any `gwscli` write.

Sign-in is a user step in a terminal: `gwscli auth setup` and `gwscli auth login`. The assistant
does not run `auth setup`, `auth login` or `auth logout`. Keep tokens and the `~/.gwscli` directory
out of chat, Git and setup logs. Stop if `gwscli auth status` shows an account other than the
expected one.

## Verify the requested sources

After activation, credential setup and restarting OpenCode:

1. `gwscli auth status` lists the read-only Gmail scopes for `ushiradineth@gmail.com`.
2. Run `opencode-assistant actual budgets months` and confirm the expected months list without
   copying budget contents into setup logs.
3. For Gmail, run a bounded `gwscli gmail search_threads` and read only the relevant messages. No
   mail sends, drafts or label changes are part of setup.
4. For Obsidian, locate and read the requested note from the configured vault. Verify a write only
   when the user has requested a concrete note change, then reread the file. Check another device
   separately before claiming that the change synced.

Report each layer separately: configured, transport registered, authenticated, selected
budget/mailbox/vault accessible, and the requested read or write verified. If credentials are
absent, give the relevant setup command and continue work that does not depend on that service.
