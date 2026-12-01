* ==============================================================================
* CH32X035F7P6 4-Channel FSR-to-USB Board (Rev A) — Shared SPICE Parameters
* ==============================================================================
* Ground truth extracted from hardware/fsr_usb_ch32x035/
*   Schematic : hardware/fsr_usb_ch32x035.kicad_sch (rev A, 2026-11-30)
*   BOM       : hardware/production/bom_jlcpcb.csv
*   Firmware  : firmware/ v2.0.0 (src/port_ch32x035/{board.c,sampler_hw.c,fsr_board.h})
*   Datasheet : docs/ch32x035/CH32X035DS0_EN_V2.3.PDF (Tables 3-13, 3-23..3-25)
*   Ref Manual: docs/ch32x035/CH32X035RM_EN_V2.0.PDF (Ch. 10 ADC)
*   FSR data  : docs/media/src/fsr400_data.py (Interlink FSR 400 PDS-10004-C)
* ==============================================================================

* ------------------------------------------------------------------------------
* 1. USER MULTIMETER MEASUREMENTS — EDIT THESE 3 VALUES WHEN YOU MEASURE YOUR
*    ACTUAL FSR400B SHORT TAIL SENSORS, THEN RE-RUN ./run_all.sh
* ------------------------------------------------------------------------------
* Default values bracket Interlink FSR 400 Short Tail datasheet curves
* (GRAPH_RF & VOUT_RF in docs/media/src/fsr400_data.py):
*   - Unpressed  : > 10 MOhm (datasheet "Non-actuated resistance > 10 MOhm";
*                  if your multimeter shows "OL", leave at 10Meg or set 100Meg)
*   - Typical    : ~15 kOhm (~100 g raspberry grasp: GRAPH_RF 15.5k, VOUT_RF 17.1k)
*   - Hardest    : ~500 Ohm (hardest fingertip squeeze / clone lower-bound check;
*                  Interlink GRAPH_RF is 1.6 kOhm at 1.9 kg, clones can go lower)
.param R_FSR_UNPRESSED = 10Meg
.param R_FSR_TYPICAL   = 15k
.param R_FSR_HARDEST   = 500

* Additional intermediate reference points from Interlink FSR 400 datasheet:
.param R_FSR_LIGHT     = 100k   ; ~26-28 g light contact (actuation ~20 g / 0.2 N)
.param R_FSR_FIRM      = 2k     ; ~1.2-1.5 kg firm pinch (GRAPH_RF: 4.2k @ 500 g, 1.9k @ 1.5 kg)

* ------------------------------------------------------------------------------
* 2. SCHEMATIC GROUND TRUTH (fsr_usb_ch32x035.kicad_sch / bom_jlcpcb.csv)
* ------------------------------------------------------------------------------
.param VDD_NOM         = 3.3    ; U2 XC6206P332MR-G (C5446), 3.3 V +-2% (3.234..3.366 V)
                                ; Also serves as CH32X035 ADC reference (ratiometric)
.param R_PD_BOARD      = 22k    ; R7-R10: 22 kOhm 1% 0603 (0603WAF2202T5E, C31850)
.param C_FILT_BOARD    = 100n   ; C5-C8:  100 nF 50 V X7R 0603 (CC0603KRX7R9BB104, C14663)
.param R_ESR_FILT      = 0.05   ; [ASSUMED] 0603 100 nF X7R ESR (~30-100 mOhm)

* ------------------------------------------------------------------------------
* 3. CH32X035F7P6 DATASHEET ADC MODEL (CH32X035DS0_EN_V2.3.PDF)
* ------------------------------------------------------------------------------
.param C_SAMP          = 21p    ; Table 3-23 p.34: Internal sample-and-hold cap CADC (typ)
.param R_SW_MAX        = 1.5k   ; Table 3-23 p.34: Sampling switch resistance RADC (worst-case max)
.param R_SW_TYP        = 0.6k   ; Table 3-23 p.34: Sampling switch resistance RADC (typ; min 0.5k)
.param C_PIN           = 5p     ; Table 3-13 p.28 (CIO) & Fig 3-8 p.35 (CP): pin + pad cap (typ)
.param I_LKG_MAX       = 2u     ; Table 3-13 p.28 (Ilkg): worst-case I/O leakage (+-2 uA max)

* ------------------------------------------------------------------------------
* 4. FIRMWARE 2.0.0 EXACT TIMING (sampler_hw.c, fsr_board.h, fsr_config.h)
* ------------------------------------------------------------------------------
* HCLK = HSI = 48 MHz (board.c:151-152)
* ADC1->CTLR3 = 0x037 -> CLK_DIV = /8 -> ADCCLK = 6.0 MHz (sampler_hw.c:71,108)
* ADC1->SAMPTR1 = 0x00FFFFFF, SAMPTR2 = 0x3FFFFFFF -> SMPx = 111b = 11 cycles (max HW setting)
* Acquisition window t_acq = 11 / 6 MHz = 1.833333 us (sampler_hw.c:72,110-111)
* Total conversion time t_conv = (11 + 13) / 6 MHz = 4.000 us (fsr_board.h:37-40)
* Default stream: 200 Hz (5.0 ms frame), OS = 16, group = 4 -> 4 scans/frame,
*   TIM2 scan trigger interval T_scan = 1.25 ms (f_scan = 800 Hz, 12.8 kS/s total)
.param T_ACQ_FW        = 1.833333u
.param T_CONV_FW       = 4.0u
.param T_SCAN_DEF      = 1.25m

* ------------------------------------------------------------------------------
* 5. EXPLICITLY LABELED ASSUMED PARASITICS (CABLE + PCB TRACE)
* ------------------------------------------------------------------------------
* Actual hand cables (fsr_wiring.md:48-53): 28 AWG twisted pair (~1 turn/cm),
*   F1 thumb 280 mm, F2 index 210 mm, F3 middle 210 mm, F4 ring 205 mm.
* Typical twisted 28 AWG PVC pair capacitance ~80-110 pF/m (~20-30 pF for 21-28 cm).
.param C_TRACE         = 2p     ; [ASSUMED] 10-25 mm 0.2 mm FR-4 trace over GND pour (~1 pF/cm)
.param R_TRACE         = 0.1    ; [ASSUMED] 25 mm 0.2 mm 1 oz Cu trace (~0.06 Ohm) + via
.param C_CABLE_SHORT   = 10p    ; [ASSUMED] Short ~10 cm twisted pair
.param C_CABLE_NOM     = 25p    ; [ASSUMED] Actual ~21-28 cm finger twisted pair
.param C_CABLE_LONG    = 80p    ; [ASSUMED] Long ~70-80 cm unshielded/twisted pair
.param R_CABLE         = 0.15   ; [ASSUMED] ~0.56 m 28 AWG round-trip (~0.12 Ohm) + GH contact
