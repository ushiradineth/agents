{
  lib,
  runCommand,
  python3,
  runtimeShell,
  poppler-utils,
  tesseract,
  cacert,
  callPackage,
  gwscliPath,
  approvalPackage ? null,
  assistantPackage ? callPackage ../../../shared/assistant/package.nix {},
}: let
  source = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./main.py ./config.py ./run.py ./reads.py ./approve.py ./widget.py];
  };
  ocr = tesseract.override {enableLanguages = ["eng"];};
in
  assert lib.hasPrefix "/" gwscliPath;
  assert lib.isDerivation assistantPackage;
  assert approvalPackage == null || lib.isDerivation approvalPackage;
    runCommand "life-server-1.0.0" {inherit gwscliPath;} ''
      mkdir -p "$out/lib/life-server" "$out/bin"
      cp ${source}/*.py "$out/lib/life-server/"
      substituteInPlace "$out/lib/life-server/config.py" \
        --replace-fail '@gwscli@' "$gwscliPath" \
        --replace-fail '@assistant@' '${assistantPackage}/bin/opencode-assistant' \
        --replace-fail '@approver@' '${
        if approvalPackage == null
        then ""
        else "${approvalPackage}/bin/life-approve"
      }' \
        --replace-fail '@pdftotext@' '${poppler-utils}/bin/pdftotext' \
        --replace-fail '@pdfinfo@' '${poppler-utils}/bin/pdfinfo' \
        --replace-fail '@pdftoppm@' '${poppler-utils}/bin/pdftoppm' \
        --replace-fail '@tesseract@' '${ocr}/bin/tesseract' \
        --replace-fail '@certificate@' '${cacert}/etc/ssl/certs/ca-bundle.crt'
      cat > "$out/bin/life-server" <<EOF
      #!${runtimeShell}
      exec ${python3}/bin/python3 -I "$out/lib/life-server/main.py" "\$@"
      EOF
      chmod +x "$out/bin/life-server"
    ''
