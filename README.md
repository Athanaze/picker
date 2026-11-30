# picker

picker is a raspberry-harvesting robot: an SO-101 arm with a Pollen Robotics [Amazing Hand](https://github.com/pollen-robotics/AmazingHand), on a small quadruped or rover. LLM pilots drive it from camera images.

## What is in this repository

- **[`hardware/`](hardware/README.md): fingertip touch for the hand.** A force sensor (FSR) under each of the four fingertips, a small USB board on the back of the hand that reads them at 200 Hz, a 3D-printed mount that also leaves room for a hand-eye camera, and the `fsr_hand` Python package and `fsr-hand` command-line tool on the robot's PC. Two board designs share one protocol and one host package: the main board uses a WCH CH32X035 and the alternative uses a Raspberry Pi RP2040. Both are assembled by JLCPCB and flashed over USB, with no programmer. Start with the [hardware README](hardware/README.md).

## Coming next: the simulator

A browser-based simulator of the raspberry harvest is in development and will be added here later. It is built with Three.js and the Rapier physics engine, and it simulates the arm and the hand, the canes and the berries. LLM pilots drive the virtual robot the same way they will drive the real one, from camera images only. The simulator is used to test pilots and grasping strategies, and to check hardware choices before buying parts.

## Licence

The picker project is released under the [MIT licence](LICENSE). Some third-party files keep their own licences: the KiCad library files in `*/hardware/lib/` stay under CC BY-SA 4.0, the prebuilt firmware files also contain third-party code (pico-sdk, TinyUSB), and drawings derived from the Amazing Hand CAD carry Pollen Robotics' CC BY 4.0 attribution. The full inventory, with the licence notices, is [hardware/THIRD_PARTY.md](hardware/THIRD_PARTY.md).
