# fold60

A folding, spill-resistant 62-key split keyboard for travel. Bluetooth and USB-C, ZMK firmware, one battery. Prototype v0.8: not yet built or qualified on hardware.

![Open fold60 showing the thumb clusters, hinge and right auxiliary controls](renders/deployed_iso.png)

| | |
|---|---|
| Layout | 2 × 31 keys: 4 × 6 staggered rows + 7 thumb keys per half, 17 mm pitch, 13° splay |
| Extras | 4 print-in-place AUX buttons on the right half |
| Switches | Kailh PG1316S low-profile, square 1U caps |
| Size | Open ~301.0 × 113.0 × 7 mm; folded ~150.5 × 113.0 × 14 mm |
| Controller | E73 (nRF52840) on the left half; FFC across the hinge to the right |
| Power | USB-C, single 302030 LiPo, slide switch, sleeps when folded (magnet + Hall sensor) |
| Spill-proofing | TPU key covers under the rigid covers, perimeter gaskets, USB gasket and port plug |

## Try the layout

* **Online:** open the live [3D preview](https://sauyon.github.io/fold60/tools/preview-3d.html) or [1:1 touch tester](https://sauyon.github.io/fold60/tools/ipad-tester.html) on GitHub Pages.
* **Paper:** print the [1:1 template](renders/fold60_1to1_print.pdf) at Actual Size (pages 1–2 are US Letter halves, page 3 is 11 × 17). Check the 100 mm ruler.
* **Tablet:** open the [touch tester](tools/ipad-tester.html) in landscape and calibrate against a card or ruler.
* **3D (local):** the [3D preview](tools/preview-3d.html) needs a local HTTP server:

```sh
python3 -m http.server 8000 --bind 127.0.0.1   # then open http://localhost:8000/tools/preview-3d.html
```

## Build one

* [docs/build.md](docs/build.md): ordering the PCBA, parts to buy, print settings, firmware, assembly and regenerating outputs.
* [docs/bringup.md](docs/bringup.md): printable order remarks and bench checklist for the first article.
* [DESIGN_LOG.md](DESIGN_LOG.md): the decisions behind the current design.

Quick checks from the repo root:

```sh
python3 -m pip install shapely pyyaml pillow trimesh manifold3d numpy networkx scipy rtree
bash scripts/check.sh
```

## Repository layout

```text
assets/mascot/   mascot SVGs and PNG
cad/             OpenSCAD source for the case
docs/            build guide and bring-up checklist
ergogen/         layout, footprints and routed PCBs
fab/             Gerber ZIPs, BOMs and placement files
renders/         print template and reference images
scripts/         generators and design checks
stls/            print plates
tests/           release, routing and firmware tests
tools/           touch tester and 3D preview
zmk/             board, shield, keymap and build targets
```

## Status and known risks

* The right half has no active parts: its 5 × 7 matrix runs straight to the E73 over a 14-pin 0.5 mm FFC.
* **Not built yet.** Switch fit and feel, panel cutting, USB power behavior (inrush, quick replug, low VBUS, suspend current), hinge cable life and print fits all need first-article measurements.
* **Spill-proofing is a design goal, not a rating.** Keep it dry until it has been tested.
* The battery connector has no reverse-polarity protection.

<p align="center">
  <img src="assets/mascot/fold60_mascot.png" width="240" alt="The fold60 mascot: the keyboard folded into a standing A-frame tent, with a smiling face on its outer shell">
</p>
