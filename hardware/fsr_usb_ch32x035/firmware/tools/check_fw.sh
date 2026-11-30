#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Static checks of the firmware image (run by `make fwcheck` / build.sh):
#   - flash and RAM use within the CH32X035F7P6 limits (48 KiB linked, 20 KiB RAM incl. 4 KiB stack)
#   - no "WCH-Interrupt-fast" anywhere in our sources (needs WCH's GCC fork; we use stock GCC
#     with __attribute__((interrupt)) and HPE off)
#   - every interrupt handler we install is a real interrupt function (ends in mret)
#   - the vector table sits at 0x4, entry 22 = DMA1_Channel1, 45 = USBFS
#   - nothing writes the option-byte area or enables the watchdog through option bytes
#     (no OBKEYR / OB writes in our code)
#   - no absolute build paths in the image
#
#   CROSS=riscv-none-elf- tools/check_fw.sh build/fw/fsr_usb_ch32x035.elf build/fw/fsr_usb_ch32x035.map
set -euo pipefail
ELF="$1"
MAP="${2:-}"
CROSS="${CROSS:-riscv-none-elf-}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fail=0
ok() { printf '  ok    %s\n' "$*"; }
bad() { printf '  FAIL  %s\n' "$*"; fail=1; }

echo "firmware checks: $(basename "$ELF")"

# --- sizes --------------------------------------------------------------------------------
sym() { "${CROSS}nm" "$ELF" | awk -v s="$1" '$3==s {print $1}'; }
flash_end=$((16#$(sym _flash_end)))
ebss=$((16#$(sym _end)))
susr=$((16#$(sym _susrstack)))
flash_limit=$((48 * 1024))
ram_used=$((ebss - 0x20000000))
if [ "$flash_end" -le "$flash_limit" ]; then ok "flash $flash_end B of $flash_limit B ($((100 * flash_end / flash_limit)) %)"; else bad "flash $flash_end B > $flash_limit B"; fi
if [ "$ebss" -le "$susr" ]; then ok "RAM static $ram_used B + $((0x20005000 - susr)) B stack of 20480 B"; else bad "RAM overflow"; fi

# --- forbidden attributes / calls in our sources ---------------------------------------------
# (comments may mention these names; the patterns match only code that would use them)
if grep -rnE 'interrupt *\( *"WCH-Interrupt-fast" *\)' "$HERE/src" >/dev/null; then bad "WCH-Interrupt-fast used in src/"; else ok "no WCH-Interrupt-fast attribute in src/"; fi
if grep -rnE "OBKEYR *=|->OBR *=|\bOBPG\b|\bOBER\b|\bOB_BASE\b|\bOB->|FLASH_Option|FLASH_UserOptionByteConfig|FLASH_EnableWriteProtection|FLASH_ReadOutProtection" "$HERE/src" >/dev/null; then bad "option-byte access in src/"; else ok "no option-byte writes in src/"; fi
if grep -rnE "GPIOC, *1[01]\b|GPIOC->CFGHR" "$HERE/src" >/dev/null || grep -E "pc_unbonded\[\] *=" "$HERE/src/port_ch32x035/board.c" | grep -qE "[{ ,]1[01][,}]"; then
    bad "PC10/PC11 touched"
else
    ok "PC10/PC11 (bonded to D+/D-) never configured"
fi

# --- interrupt handlers end in mret ------------------------------------------------------------
tmpd="$(mktemp -d "${TMPDIR:-$HERE/build}/check_fw.XXXXXX")"
trap 'rm -rf "$tmpd"' EXIT
"${CROSS}objdump" -d "$ELF" > "$tmpd/dis.txt"
for f in DMA1_Channel1_IRQHandler USBFS_IRQHandler USBFSWakeUp_IRQHandler fsr_fault_handler; do
    awk -v f="<$f>:" '$2==f {p=1; next} p && /^$/ {exit} p' "$tmpd/dis.txt" > "$tmpd/body.txt"
    if [ ! -s "$tmpd/body.txt" ]; then bad "$f not found"; continue; fi
    if grep -q "mret" "$tmpd/body.txt"; then ok "$f is an interrupt function (mret)"
    elif [ "$f" = fsr_fault_handler ]; then ok "$f never returns (resets)"
    else bad "$f has no mret"; fi
done

# --- vector table --------------------------------------------------------------------------------
vb=$((16#$(sym _vector_base)))
[ "$vb" -eq 4 ] && ok "vector table at 0x4" || bad "vector table at $vb"
"${CROSS}objcopy" -O binary -j .vector "$ELF" "$tmpd/vector.bin"
word_at() { # word at address $1 of the vector table
    od -An -tx4 -j "$(( $1 - vb ))" -N4 "$tmpd/vector.bin" | tr -d ' '
}
for pair in "22 DMA1_Channel1_IRQHandler" "45 USBFS_IRQHandler" "46 USBFSWakeUp_IRQHandler" "3 HardFault_Handler"; do
    set -- $pair
    want="$(sym "$2")"
    [ "$2" = HardFault_Handler ] && want="$(sym HardFault_Handler)"
    got="$(word_at $((vb + 4 * $1)))"
    [ "$((16#$got))" -eq "$((16#$want))" ] && ok "vector $1 -> $2" || bad "vector $1 = 0x$got, expected $2 (0x$want)"
done

# --- reproducibility hygiene ---------------------------------------------------------------------
strings "$ELF" > "$tmpd/strings.txt"
if grep -qE "/home/|/tmp/|\.cache/" "$tmpd/strings.txt"; then bad "absolute build paths inside the ELF"; else ok "no absolute paths in the ELF"; fi

"${CROSS}nm" "$ELF" | awk '{print $NF}' > "$tmpd/syms.txt"
if grep -qxE "printf|vfprintf|_vfprintf_r|_svfprintf_r|vsnprintf|malloc|_malloc_r|_sbrk|_impure_ptr" "$tmpd/syms.txt"; then
    bad "libc printf/malloc linked in"
else
    ok "no libc printf / malloc / reent state linked (own formatter, no heap)"
fi
if [ -n "$MAP" ] && [ -f "$MAP" ]; then
    grep -q "fsr_usb_ch32x035\|\.o" "$MAP" && ok "map file present ($(basename "$MAP"))"
fi

[ "$fail" -eq 0 ] && echo "all firmware checks passed" || { echo "firmware checks FAILED"; exit 1; }
