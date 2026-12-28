{
  config,
  lib,
  llm-agents,
  pkgs,
  ...
}: {
  programs.claude-code = {
    enable = true;
    package = llm-agents.packages.${pkgs.stdenv.hostPlatform.system}.claude-code;
    settings =
      {
        # Empty strings keep Claude out of commit messages and pull request descriptions.
        attribution = {
          commit = "";
          pr = "";
        };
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
}
