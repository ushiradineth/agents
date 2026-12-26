{
  description = "Agent skills, prompts and harness configuration";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-26.11";
    nixpkgs-unstable.url = "github:nixos/nixpkgs/nixpkgs-unstable";
    llm-agents.url = "github:numtide/llm-agents.nix";
    treefmt-nix = {
      url = "github:numtide/treefmt-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = {
    self,
    nixpkgs,
    treefmt-nix,
    ...
  } @ inputs: let
    systems = ["aarch64-darwin" "aarch64-linux" "x86_64-linux"];
    treefmt =
      nixpkgs.lib.genAttrs systems (system:
        treefmt-nix.lib.evalModule nixpkgs.legacyPackages.${system} ./treefmt.nix);
  in {
    homeModules.default = import ./module.nix inputs;
    formatter = builtins.mapAttrs (_: t: t.config.build.wrapper) treefmt;
    checks = builtins.mapAttrs (_: t: {formatting = t.config.build.check self;}) treefmt;
  };
}
