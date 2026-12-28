# Claude Code runtime

Use Claude Code's own tools. Load a skill with the Skill tool; the user can type `/skill-name`. For
substantive work, load `jiyu-mode` and follow one playbook. Shared skills name OpenCode tools: read
`shell` as Bash, `subagent` as Agent, `question` as AskUserQuestion, and `todowrite` as the task
list, when that tool is available. There is no context-mode plugin here.

Map shared worker roles to these agents: `general` → `jiyu-general`, `explore` → `jiyu-explore`,
`reviewer` → `jiyu-reviewer`. `jiyu-explore` and `jiyu-reviewer` have no shell or edit tools, so put
any diff or command output they need in the assignment. Use Claude Code's own permission modes and
prompts, not commands or permissions described for OpenCode or Pi.

The `assistant` role, its document reader and its Obsidian tools are not installed here. For
budgets, Gmail, tax documents and Obsidian notes, direct the user to the managed Pi or OpenCode
`assistant` rather than trying to recreate its permissions with shell commands.

## When a prompt gives you another role

The contract above describes a session the user starts directly. When your system prompt or first
message gives you a specific role, that role decides who implements, who delegates, which files may
change, whether to stop for a plan, and how to report. The usual case is Herdr's factory:

- A manager plans and delegates with the `factory` command. It doesn't implement in its session or
  use subagents, and its questions go through `factory ask`.
- A worker, planner or reviewer is a leaf. It doesn't load `jiyu-mode`, start agents or wait for
  plan approval, and it finishes with the report, message or verdict its prompt asks for, without a
  `Needs you` section.
- Jiyu in Herdr gives project work to the factory that owns it, and talks to the user in the reply
  format above.

The contract's rules on authority, secrets and unrelated changes still apply in every role.
