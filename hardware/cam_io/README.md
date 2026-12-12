# Camera arm USB controller • Rev A

This board replaces the direct Raspberry Pi PWM wiring for the [camera arm](../mechanical/cam_arm_hyperboloid/README.md). It controls two Surpass Hobby S2000ML servos, reads eight optional three-wire limit modules or dry contacts and switches two low-voltage light outputs. It is a separate board from the hand sensor and SO-101 motor adapter.

**Prototype under review.** The design target is a factory-assembled, top-side JLCPCB order with both connectors and relays populated. No order has been placed.

## Design decisions

- The central computer supplies USB power to the control circuit. A regulated 12 V supply powers the servos, relay coils and accessory loads. The two sides share ground. USB alone must be sufficient to flash a blank part and recover from a faulty application.
- The controller is an [STM32F072C8T6](https://www.st.com/en/microcontrollers-microprocessors/stm32f072c8.html) in LQFP48, JLCPCB C80488. It includes USB and a factory boot ROM. The [system bootloader reference](https://www.st.com/resource/en/application_note/an2606-stm32-microcontroller-system-memory-boot-mode-stmicroelectronics.pdf) documents its USB DFU path. A BOOT button and a separate RESET button remain accessible. The firmware must leave option bytes and readout protection alone.
- Two [TPS54302](https://www.ti.com/product/TPS54302) synchronous regulators feed independent nominal 6 V rails. Each servo plugs into its own three-pin header. There is no connection from servo power to USB VBUS.
- The 12 V input targets a 5.5 × 2.1 mm centre-positive plug matching the [Waveshare adapter](https://docs.waveshare.com/Bus_Servo_Adapter_A). Each normally open relay supplies switched, positive DC and common ground on a two-position green screw terminal. These are powered outputs for small 12 V loads.
- Each limit header supplies current-limited 3.3 V, ground and signal. A passive contact can also close signal to ground. Open switches read high. Unused channels can stay unplugged. Software-configured limits are for motion control and are not a safety-rated emergency stop.

## Verification goals

Check the electrical design, layout, exact supplier land patterns and assembly coordinates independently. Include simulations with stated assumptions, firmware tests, and a bench sequence that starts with no servos or lights attached. The finished order package must distinguish catalog stock from what the assembler actually accepts at checkout.
