cmake_minimum_required(VERSION 3.13...3.31)

# Custom board header (16 MB W25Q128 flash, LED on GPIO25, 12 MHz crystal)
set(PICO_BOARD fsr_hand_rp2040 CACHE STRING "Board type")
set(PICO_BOARD_HEADER_DIRS ${CMAKE_CURRENT_LIST_DIR}/boards)
set(PICO_PLATFORM rp2040 CACHE STRING "Platform")

include(pico_sdk_import.cmake)

project(fsr_usb VERSION 1.1.0 LANGUAGES C CXX ASM)
set(CMAKE_C_STANDARD 11)

if (PICO_SDK_VERSION_STRING VERSION_LESS "2.3.0")
    message(FATAL_ERROR "pico-sdk 2.3.0 or later required (pico_usb_reset library); found ${PICO_SDK_VERSION_STRING}")
endif()

pico_sdk_init()

# USB identity (override with -DFSR_USB_VID=0x.... -DFSR_USB_PID=0x....)
set(FSR_USB_VID "0x2E8A" CACHE STRING "USB vendor id")
set(FSR_USB_PID "0x000A" CACHE STRING "USB product id")

# bcdDevice = 0xMMmm from the project version
math(EXPR FSR_BCD "(${PROJECT_VERSION_MAJOR} << 8) | ${PROJECT_VERSION_MINOR}" OUTPUT_FORMAT HEXADECIMAL)

add_executable(fsr_usb
    src/main.c
    src/sampler.c
    src/usb_descriptors.c
)

target_include_directories(fsr_usb PRIVATE ${CMAKE_CURRENT_LIST_DIR}/src)

target_compile_definitions(fsr_usb PRIVATE
    FSR_FW_VERSION="${PROJECT_VERSION}"
    FSR_USB_BCD_DEVICE=${FSR_BCD}
    FSR_USB_VID=${FSR_USB_VID}
    FSR_USB_PID=${FSR_USB_PID}
    # Raspberry Pi reset interface + 1200-baud touch -> UF2 bootloader without the button
    PICO_ENABLE_USB_RESET_VIA_VENDOR_INTERFACE=1
    PICO_ENABLE_USB_RESET_VIA_BAUD_RATE=1
    PICO_USB_RESET_INCLUDE_DEFAULT_APP_DRIVER_CB=1
    PICO_USB_RESET_SUPPORT_MS_OS_20_DESCRIPTOR=0
    PICO_USB_RESET_BOOTSEL_ACTIVITY_LED=25
    # reproducible binary: no __DATE__ in binary info
    PICO_NO_BI_PROGRAM_BUILD_DATE=1
)

# reproducible binary: no absolute paths in any __FILE__ string, and none in the
# ELF's debug info either (the build directory and the toolchain's own include
# directories would otherwise end up in DWARF and leak the builder's home path)
get_filename_component(FSR_TOOLCHAIN_ROOT "${CMAKE_C_COMPILER}" DIRECTORY)   # .../bin
get_filename_component(FSR_TOOLCHAIN_ROOT "${FSR_TOOLCHAIN_ROOT}" DIRECTORY) # toolchain root
target_compile_options(fsr_usb PRIVATE
    -Wall -Wextra -Wno-unused-parameter
    -ffile-prefix-map=${FSR_TOOLCHAIN_ROOT}=/arm-gnu-toolchain
    -ffile-prefix-map=${PICO_SDK_PATH}=/pico-sdk
    -ffile-prefix-map=${CMAKE_CURRENT_LIST_DIR}=/fsr_usb
    -ffile-prefix-map=${CMAKE_BINARY_DIR}=/build
)

target_link_libraries(fsr_usb PRIVATE
    pico_stdlib
    pico_unique_id
    pico_bootrom
    pico_usb_reset
    hardware_adc
    hardware_dma
    hardware_watchdog
    tinyusb_device
)

pico_enable_stdio_uart(fsr_usb 0)
pico_enable_stdio_usb(fsr_usb 0)

pico_set_program_name(fsr_usb "fsr_usb")
pico_set_program_description(fsr_usb "FSR Hand Sensor: 4 FSR channels (GPIO26-29) -> USB CDC CSV/binary")
pico_set_program_version(fsr_usb "${PROJECT_VERSION}")

pico_add_extra_outputs(fsr_usb)
