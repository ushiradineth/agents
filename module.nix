inputs: {
  lib,
  pkgs,
  ...
}: {
  imports = [./harness ./shared];

  options.programs.jiyu = {
    firecrawl.enable = lib.mkEnableOption "the local Firecrawl MCP server";
    managedInstalls.enable = lib.mkEnableOption "global pnpm installs during activation";
    claude.statusLineCommand = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Command for Claude Code's status line.";
    };
  };

  config._module.args = {
    inherit (inputs) llm-agents;
    agentsUnstable = import inputs.nixpkgs-unstable {
      inherit (pkgs.stdenv.hostPlatform) system;
      config.allowUnfree = true;
    };
  };
}
