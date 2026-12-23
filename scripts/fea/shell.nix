{ pkgs ? import (builtins.fetchTarball {
    name = "nixpkgs-a349d4b3ce42";
    url = "https://github.com/NixOS/nixpkgs/archive/a349d4b3ce421fa2a68b233bf13609665ebf0884.tar.gz";
    sha256 = "1xmp76sdbga06xqd9vallq5d8jscg8hsrqnfiyk6qpl2jz47a8qa";
  }) {}
}:

pkgs.mkShell {
  name = "fold60-fea";
  packages = [
    pkgs.calculix-ccx
    pkgs.gmsh
    pkgs.nodejs
    pkgs.librsvg
    (pkgs.python3.withPackages (ps: with ps; [
      numpy
      scipy
      matplotlib
      trimesh
      shapely
      manifold3d
      gmsh
      rtree
      pytest
      networkx
      pyyaml
      reportlab
      pillow
    ]))
  ];
  shellHook = ''
    export MPLCONFIGDIR="''${MPLCONFIGDIR:-/tmp/fold60-mpl-cache}"
    mkdir -p "$MPLCONFIGDIR"
    export OMP_NUM_THREADS="''${OMP_NUM_THREADS:-4}"
  '';
}
