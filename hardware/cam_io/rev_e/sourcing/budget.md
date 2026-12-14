# Rev E3 manufacturing estimate for JLCPCB assembly BOM 4

Both estimates allow $8.00 for five bare PCBs, pending a new quote. The prototype order populates two and leaves three bare. Each per-board figure includes its share of the entire order. Freight, taxes, discounts and unquoted services are excluded.

## Savings at the same assembly quantity

All prices are USD. The comparison uses the 13 December 2026 five-assembly checkout and a two-assembly projection from the same checkout. Both new totals are estimates.

| Assembled | Reference lot | New lot | Reference each | New each | Saved each | Saved per lot |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 72.60 | 67.36 | 36.30 | **33.68** | **2.62** | 5.24 |
| 5 | 106.57 | 101.58 | 21.31 | **20.32** | **1.00** | 4.99 |

Savings per board use the lot difference before rounding.

## Factory and component costs in USD

Snapshot taken 2026-12-13T13:51:17+00:00. Checked 38 distinct codes for Economic PCBA. All met the stock threshold for both quantities. No X-ray or audit flags were set.

20 Basic, 3 Preferred Extended, 15 Extended. Each board has 120 SMT parts and 21 through-hole parts. Per board there are 319 surface joints including 16 USB contacts, 58 through-hole component joints and 4 USB shell joints. The two unplated locator holes are excluded.

**6 feeder charges per order** at USD 3.09 each apply to U1, J1, U3/U4, L1/L2, R30/R38, R31/R39. The 9 Extended through-hole types incur no feeder fee.

SMT assembly scales with 319/313 joints and manual assembly with 62/60, including the USB shell. Both also scale with the number assembled. See [pricing assumptions](README.md#what-the-budget-covers).

| Item | 2 assembled · estimate | 5 assembled · estimate |
|---|---:|---:|
| Parts including allowances | 23.85 | 52.71 |
| Extended SMT feeders | 18.54 | 18.54 |
| Setup | 8.24 | 8.24 |
| Stencil | 1.55 | 1.55 |
| Hand-soldering labor | 3.61 | 3.61 |
| SMT assembly | 1.15 | 2.87 |
| Manual assembly | 2.06 | 5.15 |
| Nitrogen reflow | 0.36 | 0.91 |
| **Assembly and parts** | 59.36 | 93.58 |
| Fabrication of five PCBs | 8.00 | 8.00 |
| **Manufacturing total** | 67.36 | 101.58 |
| **Per assembled board** | 33.68 | 20.32 |

## Cost by component for two assemblies

USD per batch, sorted by cost for two assemblies. Each total includes the feeder where applicable. The four decimals preserve the precision of the supplier export. Setup, assembly and fabrication are listed separately above.

| Part | Locations | Materials for 2 | Feeder | Total for 2 | Total for 5 |
|---|---|---:|---:|---:|---:|
| [TPS56837HRPAR](https://jlcpcb.com/partdetail/TexasInstruments-TPS56837HRPAR/C22445513) | U3, U4 | 7.9004 | 3.09 | 10.9904 | 19.7210 |
| [FXL1050-4R7-M](https://jlcpcb.com/partdetail/6172037-FXL1050_4R7M/C5359261) | L1, L2 | 1.3484 | 3.09 | 4.4384 | 6.4610 |
| [CH32X035G8R6](https://jlcpcb.com/partdetail/WCH_Jiangsu_Qin_Heng-CH32X035G8R6/C49118551) | U1 | 1.0816 | 3.09 | 4.1716 | 5.7940 |
| [RT0402BRD0721K3L](https://jlcpcb.com/partdetail/YAGEO-RT0402BRD0721K3L/C852635) | R30, R38 | 0.4980 | 3.09 | 3.5880 | 3.5880 |
| [TYPE-C-31-D-06A](https://jlcpcb.com/partdetail/24156551-TYPE_C_31_D06A/C22464422) | J1 | 0.4602 | 3.09 | 3.5502 | 4.2405 |
| [TNPW04022K00BEED](https://jlcpcb.com/partdetail/VishayIntertech-TNPW04022K00BEED/C844262) | R31, R39 | 0.2766 | 3.09 | 3.3666 | 3.6432 |
| [CL31A226KAHNNNE](https://jlcpcb.com/partdetail/13537-CL31A226KAHNNNE/C12891) | C22, C23, C25, C26, C27, C37, C38, C39, C45, C46, C30, C31, C33, C34, C35, C41, C42, C43, C47, C48 | 2.9480 | 0.00 | 2.9480 | 7.3700 |
| [G3F-12MV3](https://jlcpcb.com/partdetail/STEIPU-G3F12MV3/C771743) | K1, K2 | 1.7840 | 0.00 | 1.7840 | 3.5450 |
| [IRF4905PBF](https://jlcpcb.com/partdetail/InfineonTechnologies-IRF4905PBF/C2564) | Q1 | 1.2024 | 0.00 | 1.2024 | 3.0060 |
| [DC-005H-D020](https://jlcpcb.com/partdetail/GSwitch-DC_005HD020/C5155559) | J2 | 1.0652 | 0.00 | 1.0652 | 2.6630 |
| [SRV05-4](https://jlcpcb.com/partdetail/hongjiacheng-SRV054/C7420376) | D1, D3, D4 | 0.8500 | 0.00 | 0.8500 | 1.6150 |
| [22284030](https://jlcpcb.com/partdetail/MOLEX-22284030/C587036) | J5, J6 | 0.6258 | 0.00 | 0.6258 | 1.2516 |
| [KF350-3.5-2P](https://jlcpcb.com/partdetail/Cixi_KefaElec-KF350_3_52P/C474892) | J3, J4 | 0.5955 | 0.00 | 0.5955 | 1.3101 |
| [RYHG35V100UF6*8](https://jlcpcb.com/partdetail/HonorElec-RYHG35V100UF68/C48970442) | C60, C20 | 0.5948 | 0.00 | 0.5948 | 1.4870 |
| [2.54-1*3PPin](https://jlcpcb.com/partdetail/50265-2_54_13PPin/C49257) | J7, J8, J9, J10, J11, J12, J13, J14 | 0.5220 | 0.00 | 0.5220 | 1.2180 |
| [A30-110](https://jlcpcb.com/partdetail/Shenzhen_JDTFuse-A30110/C135409) | F2, F3 | 0.4304 | 0.00 | 0.4304 | 0.7532 |
| [0251007.NRT1L](https://jlcpcb.com/partdetail/Littelfuse-0251007NRT1L/C178931) | F1 | 0.3282 | 0.00 | 0.3282 | 0.8205 |
| [SMBJ13A](https://jlcpcb.com/partdetail/hongjiacheng-SMBJ13A/C19077567) | D5 | 0.2635 | 0.00 | 0.2635 | 0.3689 |
| [XC6206P332MR-G](https://jlcpcb.com/partdetail/TorexSemicon-XC6206P332MRG/C5446) | U2 | 0.2592 | 0.00 | 0.2592 | 0.6480 |
| [BZT52B12](https://jlcpcb.com/partdetail/hongjiacheng-BZT52B12/C22395569) | D8 | 0.2010 | 0.00 | 0.2010 | 0.2010 |
| [MMBT3904(RANGE:100-300)](https://jlcpcb.com/partdetail/21237-MMBT3904_RANGE_100_300/C20526) | Q2, Q4, Q6, Q7, Q3, Q5, Q8, Q9 | 0.1648 | 0.00 | 0.1648 | 0.4120 |
| [B5819W SL](https://jlcpcb.com/partdetail/9093-B5819WSL/C8598) | D6, D7 | 0.0944 | 0.00 | 0.0944 | 0.2360 |
| [CL10A475KO8NNNC](https://jlcpcb.com/partdetail/20375-CL10A475KO8NNNC/C19666) | C3, C5 | 0.0540 | 0.00 | 0.0540 | 0.1350 |
| [CL05B104KO5NNNC](https://jlcpcb.com/partdetail/1877-CL05B104KO5NNNC/C1525) | C4, C12, C13, C14, C15, C16, C17, C18, C19, C40, C44 | 0.0462 | 0.00 | 0.0462 | 0.1155 |
| [CC0603KRX7R9BB104](https://jlcpcb.com/partdetail/YAGEO-CC0603KRX7R9BB104/C14663) | C21, C24, C29, C32 | 0.0408 | 0.00 | 0.0408 | 0.1020 |
| [TS-1187A-B-A-B](https://jlcpcb.com/partdetail/XKBConnection-TS_1187A_B_AB/C318884) | SW1 | 0.0394 | 0.00 | 0.0394 | 0.0985 |
| [KT-0805G](https://jlcpcb.com/partdetail/Hubei_KENTOElec-KT0805G/C2297) | D2 | 0.0328 | 0.00 | 0.0328 | 0.0820 |
| [0603WAF2200T5E](https://jlcpcb.com/partdetail/23689-0603WAF2200T5E/C22962) | R46, R47, R48, R49, R50, R51, R52, R53, R37, R45 | 0.0320 | 0.00 | 0.0320 | 0.0800 |
| [0402WGF1002TCE](https://jlcpcb.com/partdetail/26487-0402WGF1002TCE/C25744) | R6, R8, R10, R12, R14, R16, R18, R20, R21, R23, R26, R55, R33, R25, R28, R56, R41 | 0.0306 | 0.00 | 0.0306 | 0.0765 |
| [0603B151K500NT](https://jlcpcb.com/partdetail/1946-0603B151K500NT/C1594) | C28, C36 | 0.0196 | 0.00 | 0.0196 | 0.0490 |
| [0402WGF1001TCE](https://jlcpcb.com/partdetail/12256-0402WGF1001TCE/C11702) | R4, R5, R7, R9, R11, R13, R15, R17, R19 | 0.0180 | 0.00 | 0.0180 | 0.0450 |
| [0402WGF2201TCE](https://jlcpcb.com/partdetail/26622-0402WGF2201TCE/C25879) | R54, R27, R32, R29, R40 | 0.0110 | 0.00 | 0.0110 | 0.0275 |
| [CL05A105KA5NQNC](https://jlcpcb.com/partdetail/53938-CL05A105KA5NQNC/C52923) | C2 | 0.0094 | 0.00 | 0.0094 | 0.0235 |
| [0402WGF1501TCE](https://jlcpcb.com/partdetail/26610-0402WGF1501TCE/C25867) | R35, R43 | 0.0072 | 0.00 | 0.0072 | 0.0180 |
| [0402WGF4701TCE](https://jlcpcb.com/partdetail/26643-0402WGF4701TCE/C25900) | R3, R34, R42 | 0.0072 | 0.00 | 0.0072 | 0.0180 |
| [0402WGF3301TCE](https://jlcpcb.com/partdetail/26633-0402WGF3301TCE/C25890) | R36, R44 | 0.0048 | 0.00 | 0.0048 | 0.0120 |
| [0402WGF4700TCE](https://jlcpcb.com/partdetail/25860-0402WGF4700TCE/C25117) | R22, R24 | 0.0036 | 0.00 | 0.0036 | 0.0090 |
| [0402WGF5101TCE](https://jlcpcb.com/partdetail/26648-0402WGF5101TCE/C25905) | R1, R2 | 0.0032 | 0.00 | 0.0032 | 0.0080 |
| **Subtotal** | | | | **42.3942** | **71.2525** |

## Component details

Quantities in the last two columns include allowances for minimums and loss. Click a part number to check current stock. The first price break is shown in USD.

| JLCPCB | MPN | Tier | Method | Per PCB | Stock | Unit | Buy for 2 | Buy for 5 |
|---|---|---|---|---:|---:|---:|---:|---:|
| [C22445513](https://jlcpcb.com/partdetail/TexasInstruments-TPS56837HRPAR/C22445513) | `TPS56837HRPAR` | Extended | SMT | 2 | 6,850 | 1.9751 | 4 | 10 |
| [C5359261](https://jlcpcb.com/partdetail/6172037-FXL1050_4R7M/C5359261) | `FXL1050-4R7-M` | Extended | SMT | 2 | 2,612 | 0.3371 | 4 | 10 |
| [C49118551](https://jlcpcb.com/partdetail/WCH_Jiangsu_Qin_Heng-CH32X035G8R6/C49118551) | `CH32X035G8R6` | Extended | SMT | 1 | 974 | 0.5408 | 2 | 5 |
| [C852635](https://jlcpcb.com/partdetail/YAGEO-RT0402BRD0721K3L/C852635) | `RT0402BRD0721K3L` | Extended | SMT | 2 | 4,692 | 0.0249 | 20 | 20 |
| [C22464422](https://jlcpcb.com/partdetail/24156551-TYPE_C_31_D06A/C22464422) | `TYPE-C-31-D-06A` | Extended | SMT | 1 | 113 | 0.2301 | 2 | 5 |
| [C844262](https://jlcpcb.com/partdetail/VishayIntertech-TNPW04022K00BEED/C844262) | `TNPW04022K00BEED` | Extended | SMT | 2 | 11,379 | 0.0461 | 6 | 12 |
| [C12891](https://jlcpcb.com/partdetail/13537-CL31A226KAHNNNE/C12891) | `CL31A226KAHNNNE` | Basic | SMT | 20 | 2,629,254 | 0.0737 | 40 | 100 |
| [C771743](https://jlcpcb.com/partdetail/STEIPU-G3F12MV3/C771743) | `G3F-12MV3` | Extended | Wave | 2 | 452 | 0.4460 | 4 | 10 |
| [C2564](https://jlcpcb.com/partdetail/InfineonTechnologies-IRF4905PBF/C2564) | `IRF4905PBF` | Extended | Wave | 1 | 24,718 | 0.6012 | 2 | 5 |
| [C5155559](https://jlcpcb.com/partdetail/GSwitch-DC_005HD020/C5155559) | `DC-005H-D020` | Extended | Wave | 1 | 2,070 | 0.5326 | 2 | 5 |
| [C7420376](https://jlcpcb.com/partdetail/hongjiacheng-SRV054/C7420376) | `SRV05-4` | Preferred | SMT | 3 | 505,304 | 0.0850 | 10 | 19 |
| [C587036](https://jlcpcb.com/partdetail/MOLEX-22284030/C587036) | `22284030` | Extended | Wave | 2 | 21,799 | 0.1043 | 6 | 12 |
| [C474892](https://jlcpcb.com/partdetail/Cixi_KefaElec-KF350_3_52P/C474892) | `KF350-3.5-2P` | Extended | Wave | 2 | 7,277 | 0.1191 | 5 | 11 |
| [C48970442](https://jlcpcb.com/partdetail/HonorElec-RYHG35V100UF68/C48970442) | `RYHG35V100UF6*8` | Extended | Wave | 2 | 1,754 | 0.1487 | 4 | 10 |
| [C49257](https://jlcpcb.com/partdetail/50265-2_54_13PPin/C49257) | `2.54-1*3PPin` | Extended | Wave | 8 | 347,684 | 0.0290 | 18 | 42 |
| [C135409](https://jlcpcb.com/partdetail/Shenzhen_JDTFuse-A30110/C135409) | `A30-110` | Extended | Wave | 2 | 5,210 | 0.0538 | 8 | 14 |
| [C178931](https://jlcpcb.com/partdetail/Littelfuse-0251007NRT1L/C178931) | `0251007.NRT1L` | Extended | Wave | 1 | 3,428 | 0.1641 | 2 | 5 |
| [C19077567](https://jlcpcb.com/partdetail/hongjiacheng-SMBJ13A/C19077567) | `SMBJ13A` | Preferred | SMT | 1 | 50,429 | 0.0527 | 5 | 7 |
| [C5446](https://jlcpcb.com/partdetail/TorexSemicon-XC6206P332MRG/C5446) | `XC6206P332MR-G` | Basic | SMT | 1 | 730,168 | 0.1296 | 2 | 5 |
| [C22395569](https://jlcpcb.com/partdetail/hongjiacheng-BZT52B12/C22395569) | `BZT52B12` | Preferred | SMT | 1 | 85,463 | 0.0134 | 15 | 15 |
| [C20526](https://jlcpcb.com/partdetail/21237-MMBT3904_RANGE_100_300/C20526) | `MMBT3904(RANGE:100-300)` | Basic | SMT | 8 | 3,495,734 | 0.0103 | 16 | 40 |
| [C8598](https://jlcpcb.com/partdetail/9093-B5819WSL/C8598) | `B5819W SL` | Basic | SMT | 2 | 1,695,756 | 0.0236 | 4 | 10 |
| [C19666](https://jlcpcb.com/partdetail/20375-CL10A475KO8NNNC/C19666) | `CL10A475KO8NNNC` | Basic | SMT | 2 | 3,806,743 | 0.0135 | 4 | 10 |
| [C1525](https://jlcpcb.com/partdetail/1877-CL05B104KO5NNNC/C1525) | `CL05B104KO5NNNC` | Basic | SMT | 11 | 35,649,425 | 0.0021 | 22 | 55 |
| [C14663](https://jlcpcb.com/partdetail/YAGEO-CC0603KRX7R9BB104/C14663) | `CC0603KRX7R9BB104` | Basic | SMT | 4 | 37,379,722 | 0.0051 | 8 | 20 |
| [C318884](https://jlcpcb.com/partdetail/XKBConnection-TS_1187A_B_AB/C318884) | `TS-1187A-B-A-B` | Basic | SMT | 1 | 377,790 | 0.0197 | 2 | 5 |
| [C2297](https://jlcpcb.com/partdetail/Hubei_KENTOElec-KT0805G/C2297) | `KT-0805G` | Basic | SMT | 1 | 3,528,593 | 0.0164 | 2 | 5 |
| [C22962](https://jlcpcb.com/partdetail/23689-0603WAF2200T5E/C22962) | `0603WAF2200T5E` | Basic | SMT | 10 | 3,113,464 | 0.0016 | 20 | 50 |
| [C25744](https://jlcpcb.com/partdetail/26487-0402WGF1002TCE/C25744) | `0402WGF1002TCE` | Basic | SMT | 17 | 34,206,869 | 0.0009 | 34 | 85 |
| [C1594](https://jlcpcb.com/partdetail/1946-0603B151K500NT/C1594) | `0603B151K500NT` | Basic | SMT | 2 | 234,952 | 0.0049 | 4 | 10 |
| [C11702](https://jlcpcb.com/partdetail/12256-0402WGF1001TCE/C11702) | `0402WGF1001TCE` | Basic | SMT | 9 | 23,785,879 | 0.0010 | 18 | 45 |
| [C25879](https://jlcpcb.com/partdetail/26622-0402WGF2201TCE/C25879) | `0402WGF2201TCE` | Basic | SMT | 5 | 3,022,977 | 0.0011 | 10 | 25 |
| [C52923](https://jlcpcb.com/partdetail/53938-CL05A105KA5NQNC/C52923) | `CL05A105KA5NQNC` | Basic | SMT | 1 | 12,258,397 | 0.0047 | 2 | 5 |
| [C25867](https://jlcpcb.com/partdetail/26610-0402WGF1501TCE/C25867) | `0402WGF1501TCE` | Basic | SMT | 2 | 1,631,301 | 0.0018 | 4 | 10 |
| [C25900](https://jlcpcb.com/partdetail/26643-0402WGF4701TCE/C25900) | `0402WGF4701TCE` | Basic | SMT | 3 | 11,838,187 | 0.0012 | 6 | 15 |
| [C25890](https://jlcpcb.com/partdetail/26633-0402WGF3301TCE/C25890) | `0402WGF3301TCE` | Basic | SMT | 2 | 1,442,783 | 0.0012 | 4 | 10 |
| [C25117](https://jlcpcb.com/partdetail/25860-0402WGF4700TCE/C25117) | `0402WGF4700TCE` | Basic | SMT | 2 | 2,239,793 | 0.0009 | 4 | 10 |
| [C25905](https://jlcpcb.com/partdetail/26648-0402WGF5101TCE/C25905) | `0402WGF5101TCE` | Basic | SMT | 2 | 9,943,801 | 0.0008 | 4 | 10 |
