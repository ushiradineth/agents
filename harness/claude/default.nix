{
  config,
  lib,
  llm-agents,
  pkgs,
  ...
}: let
  shared = ../../shared;
  skills = lib.filterAttrs (name: type: type == "directory" && builtins.pathExists (shared + "/skills/${name}/SKILL.md")) (builtins.readDir (shared + /skills));
  commandFiles = lib.filterAttrs (name: type: type == "regular" && lib.hasSuffix ".md" name) (builtins.readDir (shared + /commands));
  # A skill already gives `/<name>` and wins over a command file of the same name.
  commands = lib.filter (name: !(builtins.hasAttr name skills) && name != "assistant") (map (lib.removeSuffix ".md") (builtins.attrNames commandFiles));
  policy = lib.importJSON (shared + /policy.json);
  # Only the personal service writes ask first here; other shell rules would hang unattended workers.
  askRules = lib.pipe policy.permissions [
    (lib.filter (rule: rule.action == "shell" && rule.effect == "ask" && lib.any (prefix: lib.hasPrefix prefix rule.resource) ["gwscli " "opencode-assistant "]))
    (map (rule: "Bash(${rule.resource})"))
  ];
  agentFile = {
    name,
    description,
    tools,
    body,
  }:
    lib.concatLines [
      "---"
      "name: ${name}"
      "description: ${builtins.toJSON description}"
      tools
      "---"
      ""
      (lib.removeSuffix "\n" body)
    ];
  agents = {
    jiyu-general = agentFile {
      name = "jiyu-general";
      description = "Bounded implementation with explicit file ownership; no delegation.";
      tools = "disallowedTools: Agent";
      body = builtins.readFile (shared + /prompts/worker.md);
    };
    jiyu-explore = agentFile {
      name = "jiyu-explore";
      description = "Read-only source mapping and evidence gathering; no delegation.";
      tools = "tools: Read, Grep, Glob";
      body = ''
        Trace the assigned behavior in source. Return file locations, evidence and open questions.
        Stay read-only and do not launch agents.
      '';
    };
    jiyu-reviewer = agentFile {
      name = "jiyu-reviewer";
      description = "Read-only correctness, comment and maintainability review; no delegation.";
      tools = "tools: Read, Grep, Glob";
      body = builtins.readFile (shared + /prompts/reviewer.md);
    };
  };
  guidance = lib.concatStringsSep "\n\n" (map builtins.readFile [
    (shared + /AGENTS.md)
    (shared + /instructions/shell.md)
    (shared + /prompts/jiyu.md)
    ./instructions.md
  ]);
in {
  programs.claude-code = {
    enable = true;
    package = llm-agents.packages.${pkgs.stdenv.hostPlatform.system}.claude-code;
    context = guidance;
    settings =
      {
        # Empty strings keep Claude out of commit messages and pull request descriptions.
        attribution = {
          commit = "";
          pr = "";
        };
        permissions.ask = askRules;
      }
      // lib.optionalAttrs (config.programs.jiyu.claude.statusLineCommand != null) {
        statusLine = {
          type = "command";
          command = config.programs.jiyu.claude.statusLineCommand;
        };
      };
  };

  # Homebrew can put an older Claude CLI ahead of the managed profile on PATH.
  programs.zsh.shellAliases.claude = lib.getExe config.programs.claude-code.finalPackage;

  # One link per skill, command and agent file, so ~/.claude/skills, agents and commands stay real
  # folders that hold files nix doesn't own.
  home.file = let
    skillLinks = lib.mapAttrs' (name: _: lib.nameValuePair ".claude/skills/${name}" {source = "${shared}/skills/${name}";}) skills;
    commandLinks = lib.listToAttrs (map (name: lib.nameValuePair ".claude/commands/${name}.md" {source = "${shared}/commands/${name}.md";}) commands);
    agentFiles = lib.mapAttrs' (name: text: lib.nameValuePair ".claude/agents/${name}.md" {inherit text;}) agents;
  in
    skillLinks // commandLinks // agentFiles;
}
