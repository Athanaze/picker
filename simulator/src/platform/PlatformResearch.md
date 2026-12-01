# Mobile Field Platform Research & Trade-Off Analysis

## 1. Mission Payload & Field Requirements

An autonomous raspberry-harvesting mobile manipulator operating inside narrow orchard/high-tunnel berry rows (typical inter-row walking lane width: **0.9–1.2 m**, uneven mulched soil, irrigation drip lines, low-hanging fruiting canes at **0.45–1.15 m** height) must carry the following payload stack:

| Subsystem | Component | Mass (kg) | Approx. Cost (USD) |
| :--- | :--- | ---: | ---: |
| Manipulator Arm | SO-101 5-DOF Follower (Feetech STS3215, gripper removed) | 0.80 | $120 – $150 |
| Dexterous End-Effector | Pollen Robotics Amazing Hand (8-DOF, 8× SCS0009) + Wrist Adapter | 0.42 | $200 – $250 |
| Compute & Vision | Raspberry Pi 5 / Jetson Orin Nano + 3× USB/MIPI Cameras + Carbon Mast | 0.35 | $150 – $300 |
| Harvest Payload | Vented Punnet Bin (0.18 kg) + Cushioned Liner + ~300 g Picked Raspberries | 0.48 | $15 – $25 |
| Aux Power / Harness | 5V/12V Buck Regulators, Wiring Harness, Mount Plates | 0.30 | $40 – $60 |
| **Total Payload** | **Continuous Field Manipulation Load** | **2.35 kg** | **$525 – $785** |

**Design Payload Target:** **2.5 kg continuous** (≥ 3.5 kg peak dynamic load) with compact footprint (**≤ 0.55 m × 0.35 m**) and sub-$1,200 platform BOM—significantly cheaper and lighter than commercial quadrupeds like the **Unitree Go2**.

---

## 2. Real-World Platform Landscape (Verified Pricing & Specs)

| Platform | Category | Est. Cost (USD) | Curb Weight | Max Payload | Fit for 2.35 kg Berry Rig? | Key Engineering Trade-Off |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Unitree Go2 Air / Pro** *(Benchmark)* | Commercial 12-DOF QDD Quadruped | $1,600 (Air) / $2,800–$3,790 (Pro/EDU) | ~15.0 kg | 7 – 10 kg | Overbuilt / Expensive | Heavy (15 kg) & costly; Go2 Air lacks open low-level SDK (EDU is $3,700+). Oversized (70 cm long) for a 2.35 kg low-cost arm. |
| **Petoi Bittle / Bittle X** | Desktop STEM Micro-Quadruped | $250 – $350 | 0.29 kg | 0.05 – 0.10 kg | **No** | Palm-sized hobby servos cannot lift even a single SO-101 link. Strictly tabletop education. |
| **Stanford Pupper / Pupper V3** | University 12-DOF Compact Quadruped | $600 – $1,000 (DIY BOM) | ~1.5 kg | 0.20 – 0.50 kg | **No** | Great RL/ROS 2 teaching dog, but actuators saturate above ~0.5 kg payload; cannot carry arm + bin. |
| **Luwu XGO-Mini / XGO 2** | Desktop Serial-Servo Quadruped | $750 – $1,400 | ~0.7 – 1.2 kg | < 0.20 kg | **No** | Serial bus servos designed only for its tiny built-in gripper (tens of grams); overheats under 2 kg external load. |
| **ODRI Solo-12** | Open-Source Research Brushless Quadruped | $4,000 – $6,000 (self-sourced) | ~2.5 kg | 1.0 – 1.5 kg | **Marginal / Costly** | Ultra-lightweight dynamic benchmark, but custom electronics/machining drive BOM well above Go2 and payload is tight for 2.35 kg. |
| **OpenDog V3** *(James Bruton)* | Heavy DIY Cycloidal Quadruped | $2,000 – $3,300 | ~13.4 kg | 3.0 – 5.0 kg | Heavy / Expensive | Proves DIY 3D-printed brushless legs carry 3–5 kg, but large mass & ODrive BOM exceed compact budget target. |
| **AgriPup-Q12** *(Simulated Default — Compact QDD Mini-Cheetah-lite / Pupper-XL Class)* | DIY 12-DOF Brushless QDD Field Quadruped | **$850 – $1,150** (DIY BOM) | **~5.2 kg** | **3.5 – 4.5 kg** | **Yes (Best Legged)** | Uses commodity 5010/GL60 BLDCs + 8:1 planetary QDD + CAN ESCs + 2 mm carbon plates + PETG shrouds. Steps over mulch furrows & drip tubes; **active crouch/pitch/roll** extends SO-101 vertical reach by ±0.12 m! |
| **LeKiwi** *(LeRobot 3-Wheel Omni Base)* | Indoor Holonomic Base | $150 – $250 (DIY) | ~1.8 kg | ~2.5 – 3.5 kg | **Indoors Only** | Fantastic ultra-cheap LeRobot match on smooth floors, but small plastic omni-wheel rollers jam instantly in wet soil, straw mulch, and orchard ruts. |
| **LeRover-4WD** *(Simulated Alt — Waveshare UGV / 2020 Extrusion 4WD Rover)* | DIY 4WD Agricultural Mini-Rover | **$280 – $420** (DIY BOM) | **~4.6 kg** | **6.0 – 10.0 kg** | **Yes (Best Value)** | 2020 aluminum extrusion frame + 4× 24V high-torque planetary gearmotors + 120 mm knobby agricultural rubber tires + coil-spring rocker suspension. Zero standing power draw & 3× battery life, but fixed deck height (no crouch/pitch assist). |

---

## 3. Honest Engineering Trade-Offs: Quadruped vs. 4WD Mini-Rover

### Why **AgriPup-Q12** (Compact QDD Quadruped — Default) Wins on Manipulation Agility
1. **Whole-Body Reach Extension:** The SO-101 has a ~0.50 m nominal reach radius. By adjusting body standing height (**0.24 m – 0.46 m**) and tilting body pitch/roll (**±14°**), a compact quadruped acts as a 6-DOF mobile torso beneath the 5-DOF arm—reaching low fruiting spurs near the mulch as well as high upper-trellis berries without a tall, top-heavy mast.
2. **Obstacle & Mulch-Row Compliance:** Stepping over 4–6 cm irrigation drip hoses, fallen canes, muddy ruts, and raised bed shoulders without disturbing root zones or compacting wet soil.
3. **Zero-Radius Lateral Repositioning:** Pure holonomic sidestepping (`vy`) parallel to the trellis row keeps the arm facing perpendicularly into the bush.
4. **Honest Downsides:** Higher BOM (~$950 vs ~$350), continuous static holding current (~35–60 W just standing with 2.35 kg load → ~45–60 min runtime on a 6S 5000 mAh LiPo), higher mechanical complexity (12 brushless actuators + 12 CAN drivers).

### Why **LeRover-4WD** (Budget 4WD Mini-Rover — Selectable Alternative) Wins on Cost & Endurance
1. **Unbeatable Cost & Payload Margin:** ~$280–$420 BOM delivers **6–10 kg** payload capacity—enough for multiple full raspberry flats, larger batteries, and zero actuator thermal stress.
2. **Endurance:** Zero static holding power while parked next to a bush picking berries → **2.5–4+ hours** per charge on the same 6S LiPo pack.
3. **Field Ruggedness:** Sealed brushed/brushless planetary hub drives and knobby rubber tires tolerate mud, rain, and dust far better than exposed open-source QDD joints.
4. **Honest Downsides:** Non-holonomic skid-steering tears up loose mulch during tight turns, fixed chassis height forces the SO-101 to rely solely on its own kinematic envelope, and rough ruts transfer tilt directly to the arm base.

---

## 4. Concise Simulator UI Summary Card

> **AgriPup-Q12 (Compact 12-DOF QDD Quadruped — Default)**
> - **Est. DIY BOM:** ~$950 *(~40–65% less than Unitree Go2 Air/Pro)*
> - **Footprint / Mass:** 0.52 × 0.30 × 0.36 m · 5.2 kg curb · 4.0 kg payload *(carries 2.35 kg SO-101 + Amazing Hand + Bin easily)*
> - **Key Edge:** Active body height (0.24–0.46 m) + pitch/roll posture assists SO-101 reach; steps over mulch ruts & drip lines; holonomic lateral crab-walk along berry rows.
> - **Trade-off:** ~50 min runtime (standing torque draw) & 12-actuator complexity.
>
> **LeRover-4WD (Budget 4WD Agricultural Mini-Rover — Alternative)**
> - **Est. DIY BOM:** ~$340 *(70% less than AgriPup-Q12; outperforms LeKiwi omni-wheels on soil/mulch)*
> - **Footprint / Mass:** 0.54 × 0.36 × 0.34 m · 4.6 kg curb · 8.0 kg payload
> - **Key Edge:** 3.5 hr runtime (zero parked power draw), passive coil-spring rocker suspension, knobby rubber farm tires, dead-simple field repair.
> - **Trade-off:** Fixed deck height (no crouch/pitch assist) & non-holonomic skid-steer turns.
>
> *Why not Petoi Bittle ($320) or Stanford Pupper ($800)?* Real-world payload limits (0.1 kg / 0.5 kg) cannot support a 2.35 kg SO-101 + Amazing Hand + harvest bin stack.
