#pragma once

// Call only after disarming, draining the CDC reply and disconnecting USB.
_Noreturn void reboot_to_dfu(void);
