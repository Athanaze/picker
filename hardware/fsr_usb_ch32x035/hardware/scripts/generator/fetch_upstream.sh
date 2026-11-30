#!/bin/bash
# Download the few KiCad library files this board's lib/ is built from, pinned to the KiCad 10.0.8
# library tags and checked against sha256 sums. Only needed for `rebuild.sh --lib`: the generated
# lib/ is committed, so the project opens without this step.
#
#   FSR_UPSTREAM=<dir> scripts/generator/fetch_upstream.sh       (default dir: ~/.cache/fsr_usb_ch32x035-upstream)
#
# Licences: kicad-footprints and kicad-packages3D are CC-BY-SA 4.0 with the KiCad library exception,
# kicad-symbols the same; see lib/3dmodels/LICENSES.md.
set -euo pipefail
TAG=10.0.8
DST=${FSR_UPSTREAM:-$HOME/.cache/fsr_usb_ch32x035-upstream}
mkdir -p "$DST"
while read -r sum repo path; do
  [ -z "$sum" ] && continue
  out="$DST/$repo/$path"
  if [ -f "$out" ] && echo "$sum  $out" | sha256sum -c --status; then continue; fi
  mkdir -p "$(dirname "$out")"
  curl -sfL -m 120 "https://gitlab.com/kicad/libraries/$repo/-/raw/$TAG/$path" -o "$out.part"
  echo "$sum  $out.part" | sha256sum -c --status || { echo "sha256 mismatch: $repo/$path" >&2; rm -f "$out.part"; exit 1; }
  mv "$out.part" "$out"
  echo "fetched $repo/$path"
done <<'EOF'
b7ca3a31dd45c1225609f9b94e8ba1534bd16edd193628c8d67a8ea669b26b72 kicad-footprints Package_SO.pretty/TSSOP-20_4.4x6.5mm_P0.65mm.kicad_mod
985f322473c9ef1ab4cf2fd290304dcf3a0c55c7bd7d65f9049b6b1bc3299670 kicad-footprints Connector_JST.pretty/JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal.kicad_mod
97339947f3a7196470ec2f1d9f9b92bb2fc2ab66ad53be0cf105192585ef3c9a kicad-packages3D Package_SO.3dshapes/TSSOP-20_4.4x6.5mm_P0.65mm.step
5a6b7dc9f24b3e12dafe0a70189e9b9102689f2fb2b2866ad35fa8605756ca8a kicad-packages3D Connector_JST.3dshapes/JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal.step
6338ce740fa231c2d3dcc6384e0576994a47240a312a21413cb85d76990a69a0 kicad-packages3D Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step
EOF
echo "upstream files in $DST"
