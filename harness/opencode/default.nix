{
  config,
  llm-agents,
  pkgs,
  ...
}: let
  shared = ../../shared;
  browse = pkgs.callPackage ./browse.nix {};
  firecrawl = pkgs.callPackage ./firecrawl/package.nix {};
  withBrowse = pkgs.lib.meta.availableOn pkgs.stdenv.hostPlatform browse;
  withFirecrawl = config.programs.jiyu.firecrawl.enable && pkgs.lib.meta.availableOn pkgs.stdenv.hostPlatform firecrawl;
  servers =
    pkgs.lib.optionalAttrs withBrowse {
      browse = {
        type = "local";
        command = ["${browse}/bin/browse" "mcp"];
        cwd = "{env:HOME}";
        pool = true;
      };
    }
    // pkgs.lib.optionalAttrs withFirecrawl {
      firecrawl = {
        type = "local";
        command = ["${firecrawl}/bin/firecrawl-local" "mcp" "--public-only"];
        cwd = "{env:HOME}";
        disabled = true;
        pool = true;
        codemode = false;
        timeout.execution = 60000;
      };
    };
  settings = pkgs.writeText "opencode.json" (builtins.toJSON (pkgs.lib.recursiveUpdate (import ./config.nix) {mcp = {inherit servers;};}));
  files = pkgs.runCommand "opencode-config" {} ''
    mkdir -p "$out/plugins"
    cp -R ${./config/plugins/obsidian} "$out/plugins/obsidian"
    ln -s ${./config/HARNESS.md} "$out/HARNESS.md"
    ln -s ${./config/cli.json} "$out/cli.json"
    ln -s ${settings} "$out/opencode.json"
    cp -R ${shared}/{AGENTS.md,CLAUDE.md,commands,instructions,prompts,skills,tools} "$out/"
  '';
  # OpenCode skips plugin files that are links, which is how `recursive` installs them. The guard is
  # linked as a folder instead, from a tree where its relative imports resolve.
  credentialGuard = pkgs.runCommand "opencode-credential-guard" {} ''
    mkdir -p "$out/plugins"
    cp -R ${./config/plugins/assistant-credentials} "$out/plugins/assistant-credentials"
    cp ${shared + "/assistant-credentials.ts"} "$out/assistant-credentials.ts"
    cp ${shared + "/policy.json"} "$out/policy.json"
  '';
in {
  imports = [./terminal];

  home.packages =
    [
      (import ./package.nix {
        inherit pkgs;
        upstream = llm-agents.packages.${pkgs.stdenv.hostPlatform.system}.opencode2;
      })
      pkgs.nodejs
    ]
    ++ pkgs.lib.optional withBrowse browse
    ++ pkgs.lib.optional withFirecrawl firecrawl;

  home.file.".config/opencode/plugins/assistant-credentials".source = "${credentialGuard}/plugins/assistant-credentials";

  home.file.".config/opencode" = {
    recursive = true;
    source = files;
  };
}
