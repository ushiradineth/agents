{
  lib,
  runCommand,
  writeText,
  python3,
  runtimeShell,
  callPackage,
  claudePackage,
  gwscliPath,
  serverPackage ? callPackage ./server/package.nix {inherit gwscliPath;},
}: let
  settings = writeText "life-settings.json" (builtins.toJSON {
    permissions = {
      allow = ["mcp__life__*"];
      deny = ["Read(//**)"];
      denyInsteadOfPrompting = true;
      disableAutoMode = "disable";
    };
    disableAgentView = true;
    disableAllHooks = true;
    disableClaudeAiConnectors = true;
    disableRemoteControl = true;
    enableArtifact = false;
    autoMemoryEnabled = false;
    crossSessionInbound = "refuse";
  });
  mcp = writeText "life-mcp.json" (builtins.toJSON {
    mcpServers.life.command = "${serverPackage}/bin/life-server";
  });
in
  runCommand "life-1.0.0" {} ''
    mkdir -p "$out/bin" "$out/lib"
    cp ${./launch.py} "$out/lib/launch.py"
    substituteInPlace "$out/lib/launch.py" \
      --replace-fail '@claude@' '${lib.getExe claudePackage}' \
      --replace-fail '@serverlib@' '${serverPackage}/lib/life-server' \
      --replace-fail '@settings@' '${settings}' \
      --replace-fail '@mcp@' '${mcp}' \
      --replace-fail '@prompt@' '${./prompt.md}' \
      --replace-fail '@prefix@' "$out/lib/shell-prefix"
    cat > "$out/lib/shell-prefix" <<'EOF'
    #!${runtimeShell}
    [ "$#" -eq 1 ] && [ "$1" = '${serverPackage}/bin/life-server' ] && exec "$1"
    echo 'life refused this command.' >&2
    exit 126
    EOF
    cat > "$out/bin/life" <<EOF
    #!${runtimeShell}
    exec ${python3}/bin/python3 -I "$out/lib/launch.py" "\$@"
    EOF
    chmod +x "$out/bin/life" "$out/lib/shell-prefix"
  ''
