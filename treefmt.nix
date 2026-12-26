{
  projectRootFile = "flake.nix";
  programs = {
    alejandra.enable = true;
    prettier = {
      enable = true;
      includes = [
        "*.json"
        "*.js"
        "*.mjs"
        "*.ts"
        "*.mts"
        "*.md"
        "*.yaml"
        "*.yml"
        "*.css"
      ];
      excludes = [
        "flake.lock"
      ];
    };
    shfmt = {
      enable = true;
      indent_size = 2;
    };
    shellcheck.enable = true;
    deadnix.enable = true;
    statix.enable = true;
    typos = {
      enable = true;
      configFile = ".typos.toml";
    };
  };
}
