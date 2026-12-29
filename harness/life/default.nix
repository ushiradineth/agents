{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.programs.jiyu.life;
in {
  options.programs.jiyu.life = {
    enable = lib.mkEnableOption "the read-only life session";
    claudePackage = lib.mkOption {
      type = lib.types.package;
      default = config.programs.claude-code.package;
      description = "Claude Code package; its running version must match life's pin.";
    };
    gwscliPath = lib.mkOption {
      type = lib.types.str;
      description = "Absolute path to the installed gwscli executable.";
    };
  };
  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = pkgs.stdenv.hostPlatform.isDarwin;
        message = "life is available only on macOS.";
      }
    ];
    home.packages = [
      (pkgs.callPackage ./package.nix {
        inherit (cfg) claudePackage gwscliPath;
      })
    ];
  };
}
