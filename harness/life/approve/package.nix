{
  lib,
  stdenv,
}:
stdenv.mkDerivation {
  pname = "life-approve";
  version = "1";
  src = ./.;
  buildPhase = ''
    runHook preBuild
    $CC -fobjc-arc -Wall -Wextra -Werror -Wno-deprecated-declarations \
      -framework AppKit -framework LocalAuthentication main.m -o life-approve
    runHook postBuild
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 life-approve "$out/bin/life-approve"
    runHook postInstall
  '';
  meta.platforms = lib.platforms.darwin;
}
