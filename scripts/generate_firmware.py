#!/usr/bin/env python3
"""Generate a deterministic PlatformIO firmware project from a design spec.

Input (stdin JSON):
{
  "outputDir": "/abs/project",          // required, absolute
  "firmware": {
     "language": "c" | "cpp" | "rust" | "micropython",
     "target": "esp32s3" | "esp32" | "stm32" | "rp2040" | "nrf52" | "atmega" | "native",
     "entry": "src/main.c",
     "mcuRef": "U1",                    // optional
     "pins": [{ "pin": "4", "net": "SDA", "function": "i2c.sda" }]
  },
  "environment": "native"               // optional PlatformIO env override
}

The script writes `platformio.ini`, the entry source, a generated
`include/hermod_board.h` pin/feature header, `hermod.firmware.json` and a short
README. It does not run PlatformIO. C is generated natively for native/ESP32
(ESP-IDF); other embedded targets use the Arduino framework and therefore a
C++ entry, reported as `languageAdjusted`. Templates print the target and pin
contract, include a deterministic tick loop, and initialize the I2C bus when
the pin contract declares `i2c.*` functions.
"""

import json
import os
import re
import sys

SCHEMA_VERSION = "brokkr.evidence.v1"
TOOL = "brokkr_generate_firmware"
LIBRARY_VERSION = "hermod-brokkr-generate-firmware@0.1.0"
ENV_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
SUPPORTED_LANGUAGES = ("c", "cpp")
MAX_FILES = 8

TARGETS = {
    "native": {
        "platform": "native",
        "board": None,
        "framework": None,
        "cLanguage": True,
    },
    "esp32s3": {
        "platform": "espressif32",
        "board": "esp32-s3-devkitc-1",
        "framework": None,
        "cLanguage": True,
    },
    "esp32": {
        "platform": "espressif32",
        "board": "esp32dev",
        "framework": None,
        "cLanguage": True,
    },
    "stm32": {
        "platform": "ststm32",
        "board": "nucleo_f103rb",
        "framework": "arduino",
        "cLanguage": False,
    },
    "rp2040": {
        "platform": "raspberrypi",
        "board": "pico",
        "framework": "arduino",
        "cLanguage": False,
    },
    "nrf52": {
        "platform": "nordicnrf52",
        "board": "nrf52840_dk",
        "framework": "arduino",
        "cLanguage": False,
    },
    "atmega": {
        "platform": "atmelavr",
        "board": "uno",
        "framework": "arduino",
        "cLanguage": False,
    },
}


def emit(passed, evidence, errors, details):
    print(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "passed": passed,
                "tool": TOOL,
                "library_version": LIBRARY_VERSION,
                "evidence": evidence,
                "errors": errors,
                "details": details,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )


def fail(code, message, details=None):
    emit(False, [], [{"code": code, "message": message}], details or {})


def read_firmware(raw):
    if not isinstance(raw, dict):
        raise ValueError("firmware must be an object.")
    language = raw.get("language")
    target = raw.get("target")
    entry = raw.get("entry")
    if not isinstance(language, str) or language.strip() == "":
        raise ValueError("firmware.language must be a non-empty string.")
    if not isinstance(target, str) or target.strip() == "":
        raise ValueError("firmware.target must be a non-empty string.")
    if not isinstance(entry, str) or entry.strip() == "":
        raise ValueError("firmware.entry must be a non-empty string.")
    pins = raw.get("pins", [])
    if pins is None:
        pins = []
    if not isinstance(pins, list):
        raise ValueError("firmware.pins must be an array.")
    normalized_pins = []
    for index, pin in enumerate(pins):
        if (
            not isinstance(pin, dict)
            or not isinstance(pin.get("pin"), str)
            or pin["pin"].strip() == ""
            or not isinstance(pin.get("net"), str)
            or pin["net"].strip() == ""
        ):
            raise ValueError(f"firmware.pins[{index}] needs non-empty pin/net strings.")
        entry_pin = {"pin": pin["pin"].strip(), "net": pin["net"].strip()}
        if isinstance(pin.get("function"), str) and pin["function"].strip() != "":
            entry_pin["function"] = pin["function"].strip()
        normalized_pins.append(entry_pin)
    mcu_ref = raw.get("mcuRef")
    if mcu_ref is not None and not isinstance(mcu_ref, str):
        raise ValueError("firmware.mcuRef must be a string.")
    usb = raw.get("usb")
    normalized_usb = None
    if usb is not None:
        if not isinstance(usb, dict):
            raise ValueError("firmware.usb must be an object.")
        usb_class = usb.get("class")
        if usb_class not in ("cdc", "hid"):
            raise ValueError("firmware.usb.class must be cdc or hid.")
        product_name = usb.get("productName")
        if product_name is not None and not isinstance(product_name, str):
            raise ValueError("firmware.usb.productName must be a string.")
        normalized_usb = {"class": usb_class}
        if isinstance(product_name, str) and product_name.strip() != "":
            normalized_usb["productName"] = product_name.strip()
    i2c_devices = raw.get("i2cDevices", [])
    if i2c_devices is None:
        i2c_devices = []
    if not isinstance(i2c_devices, list):
        raise ValueError("firmware.i2cDevices must be an array.")
    normalized_devices = []
    seen_addresses = set()
    for index, device in enumerate(i2c_devices):
        if (
            not isinstance(device, dict)
            or not isinstance(device.get("blockId"), str)
            or device["blockId"].strip() == ""
            or not isinstance(device.get("kind"), str)
            or device["kind"].strip() == ""
            or not isinstance(device.get("address"), int)
            or isinstance(device.get("address"), bool)
            or not 0x08 <= device["address"] <= 0x77
        ):
            raise ValueError(
                f"firmware.i2cDevices[{index}] needs blockId/kind strings and an integer address in 0x08-0x77."
            )
        if device["address"] in seen_addresses:
            raise ValueError(f"firmware.i2cDevices[{index}] duplicates address 0x{device['address']:02x}.")
        seen_addresses.add(device["address"])
        normalized_devices.append(
            {
                "blockId": device["blockId"].strip(),
                "kind": device["kind"].strip(),
                "address": device["address"],
            }
        )
    return {
        "language": language.strip().lower(),
        "target": target.strip().lower(),
        "entry": entry.strip(),
        "mcuRef": None if mcu_ref is None or mcu_ref.strip() == "" else mcu_ref.strip(),
        "pins": normalized_pins,
        "usb": normalized_usb,
        "i2cDevices": normalized_devices,
    }


def c_quote(value):
    return json.dumps(str(value), ensure_ascii=False)


def pin_has_feature(pins, prefix):
    return 1 if any(
        isinstance(pin.get("function"), str)
        and pin["function"].startswith(prefix)
        for pin in pins
    ) else 0


def header_for(target, pins, usb=None, i2c_devices=None):
    has_i2c = pin_has_feature(pins, "i2c.")
    has_usb = pin_has_feature(pins, "usb.")
    usb_class = usb["class"] if usb is not None else "none"
    usb_product = usb.get("productName", "") if usb is not None else ""
    devices = i2c_devices or []
    lines = [
        "/* Generated by Hermod (brokkr_generate_firmware). */",
        "#ifndef HERMOD_BOARD_H",
        "#define HERMOD_BOARD_H",
        "",
        f"#define HERMOD_TARGET {c_quote(target)}",
        f"#define HERMOD_PIN_COUNT {len(pins)}",
        f"#define HERMOD_HAS_I2C {has_i2c}",
        f"#define HERMOD_HAS_USB {has_usb}",
        f"#define HERMOD_USB_CLASS {c_quote(usb_class)}",
        f"#define HERMOD_USB_PRODUCT {c_quote(usb_product)}",
        f"#define HERMOD_HAS_USB_DESCRIPTOR {1 if usb is not None else 0}",
        '#define HERMOD_FRAME_PROTOCOL "hermod-frame@1"',
        f"#define HERMOD_I2C_DEVICE_COUNT {len(devices)}",
        "",
        "typedef struct {",
        "    const char *pin;",
        "    const char *net;",
        "    const char *function;",
        "} hermod_pin_t;",
        "",
        "/* USB device descriptor skeleton (class cdc|hid|none). Attach your",
        " * platform USB stack to HERMOD_USB without changing pin/feature macros. */",
        "typedef struct {",
        "    const char *usb_class;",
        "    const char *product_name;",
        "} hermod_usb_config_t;",
        "",
        "static const hermod_usb_config_t HERMOD_USB = {",
        f"    HERMOD_USB_CLASS,",
        f"    HERMOD_USB_PRODUCT,",
        "};",
        "",
        "/* Deterministic I2C device table from the firmware manifest. */",
        "typedef struct {",
        "    const char *block_id;",
        "    const char *kind;",
        "    unsigned int address;",
        "} hermod_i2c_device_t;",
        "",
    ]
    if devices:
        lines.append(
            "static const hermod_i2c_device_t HERMOD_I2C_DEVICES[HERMOD_I2C_DEVICE_COUNT] = {"
        )
        for device in devices:
            lines.append(
                "    {"
                + c_quote(device["blockId"])
                + ", "
                + c_quote(device["kind"])
                + ", 0x"
                + format(device["address"], "02x")
                + "u},"
            )
        lines.append("};")
    else:
        lines.append(
            "/* No I2C devices declared in the firmware manifest. */"
        )
    lines.append("")
    if pins:
        lines.append(
            "static const hermod_pin_t HERMOD_PINS[HERMOD_PIN_COUNT] = {"
        )
        for pin in pins:
            lines.append(
                "    {"
                + c_quote(pin["pin"])
                + ", "
                + c_quote(pin["net"])
                + ", "
                + c_quote(pin.get("function", ""))
                + "},"
            )
        lines.append("};")
    else:
        lines.append(
            "/* No pin contract declared; select an MCU or generate a schematic first. */"
        )
    lines.extend(["", "#endif", ""])
    return "\n".join(lines)


HID_REPORT_DESCRIPTOR = [
    0x06, 0x00, 0xFF,  # Usage Page (Vendor Defined 0xFF00)
    0x09, 0x01,        # Usage (0x01)
    0xA1, 0x01,        # Collection (Application)
    0x15, 0x00,        # Logical Minimum (0)
    0x26, 0xFF, 0x00,  # Logical Maximum (255)
    0x75, 0x08,        # Report Size (8)
    0x95, 0x40,        # Report Count (64)
    0x09, 0x02,        # Usage (0x02)
    0x81, 0x02,        # Input (Data, Var, Abs)
    0x95, 0x40,        # Report Count (64)
    0x09, 0x03,        # Usage (0x03)
    0x91, 0x02,        # Output (Data, Var, Abs)
    0x95, 0x01,        # Report Count (1)
    0x09, 0x04,        # Usage (0x04)
    0xB1, 0x02,        # Feature (Data, Var, Abs)
    0xC0,              # End Collection
]


def usb_descriptor_header(usb):
    if usb is None:
        return None
    lines = [
        "/* Generated by Hermod (brokkr_generate_firmware). */",
        "#ifndef HERMOD_USB_DESCRIPTOR_H",
        "#define HERMOD_USB_DESCRIPTOR_H",
        "",
        f"#define HERMOD_USB_DESCRIPTOR_KIND {c_quote(usb['class'])}",
    ]
    if usb["class"] == "cdc":
        lines.extend(
            [
                "#define HERMOD_USB_CDC_BAUD 115200u",
                "#define HERMOD_USB_CDC_DATA_BITS 8u",
                "#define HERMOD_USB_CDC_PARITY 0u",
                "#define HERMOD_USB_CDC_STOP_BITS 1u",
                "",
                "typedef struct {",
                "    unsigned int baud;",
                "    unsigned char data_bits;",
                "    unsigned char parity;",
                "    unsigned char stop_bits;",
                "} hermod_usb_cdc_config_t;",
                "",
                "static const hermod_usb_cdc_config_t HERMOD_USB_CDC = {",
                "    HERMOD_USB_CDC_BAUD,",
                "    HERMOD_USB_CDC_DATA_BITS,",
                "    HERMOD_USB_CDC_PARITY,",
                "    HERMOD_USB_CDC_STOP_BITS,",
                "};",
            ]
        )
    else:
        lines.extend(
            [
                "#define HERMOD_HID_REPORT_BYTES 64u",
                f"#define HERMOD_HID_REPORT_DESCRIPTOR_LENGTH {len(HID_REPORT_DESCRIPTOR)}u",
                "",
                "/* Vendor-defined 64-byte input/output HID report descriptor. */",
                "static const unsigned char HERMOD_HID_REPORT_DESCRIPTOR[HERMOD_HID_REPORT_DESCRIPTOR_LENGTH] = {",
            ]
        )
        for index in range(0, len(HID_REPORT_DESCRIPTOR), 4):
            chunk = HID_REPORT_DESCRIPTOR[index : index + 4]
            lines.append("    " + ", ".join(f"0x{value:02X}" for value in chunk) + ",")
        lines.append("};")
    lines.extend(["", "#endif", ""])
    return "\n".join(lines)


def usb_descriptor_details(usb):
    if usb is None:
        return None
    if usb["class"] == "cdc":
        return {
            "kind": "cdc",
            "baud": 115200,
            "dataBits": 8,
            "parity": "N",
            "stopBits": 1,
        }
    return {
        "kind": "hid",
        "reportBytes": 64,
        "descriptorLength": len(HID_REPORT_DESCRIPTOR),
    }


HERMOD_DEMO_VALUE_PLACEHOLDER = (
    "static double hermod_demo_value(const char *kind, int tick) {\n"
    "    double base = 0.0;\n"
    '    if (strcmp(kind, "temperature") == 0) base = 24.0;\n'
    '    else if (strcmp(kind, "humidity") == 0) base = 48.0;\n'
    '    else if (strcmp(kind, "pressure") == 0) base = 1013.2;\n'
    '    else if (strcmp(kind, "imu") == 0) base = 0.0;\n'
    "    else return 0.0;\n"
    "    return base + 0.1 * (double)tick;\n"
    "}\n\n"
)

HERMOD_USB_DESCRIPTOR_INCLUDE = (
    "#if HERMOD_HAS_USB_DESCRIPTOR\n"
    '#include "hermod_usb_descriptor.h"\n'
    "#endif\n"
)

HERMOD_USB_DESCRIPTOR_PRINTF = (
    "#if HERMOD_HAS_USB_DESCRIPTOR\n"
    "#if defined(HERMOD_USB_CDC_BAUD)\n"
    '    printf("usb_descriptor kind=%s baud=%u data_bits=%u parity=%u stop_bits=%u\\n",\n'
    "           HERMOD_USB_DESCRIPTOR_KIND, (unsigned)HERMOD_USB_CDC.baud,\n"
    "           (unsigned)HERMOD_USB_CDC.data_bits, (unsigned)HERMOD_USB_CDC.parity,\n"
    "           (unsigned)HERMOD_USB_CDC.stop_bits);\n"
    "#else\n"
    '    printf("usb_descriptor kind=%s report_bytes=%u descriptor_length=%u\\n",\n'
    "           HERMOD_USB_DESCRIPTOR_KIND, (unsigned)HERMOD_HID_REPORT_BYTES,\n"
    "           (unsigned)HERMOD_HID_REPORT_DESCRIPTOR_LENGTH);\n"
    "#endif\n"
    "#endif\n"
)

HERMOD_USB_DESCRIPTOR_SERIAL = (
    "#if HERMOD_HAS_USB_DESCRIPTOR\n"
    '    Serial.print("usb_descriptor kind=");\n'
    "    Serial.print(HERMOD_USB_DESCRIPTOR_KIND);\n"
    "#if defined(HERMOD_USB_CDC_BAUD)\n"
    '    Serial.print(" baud=");\n'
    "    Serial.print((unsigned)HERMOD_USB_CDC.baud);\n"
    '    Serial.print(" data_bits=");\n'
    "    Serial.print((unsigned)HERMOD_USB_CDC.data_bits);\n"
    '    Serial.print(" parity=");\n'
    "    Serial.print((unsigned)HERMOD_USB_CDC.parity);\n"
    '    Serial.print(" stop_bits=");\n'
    "    Serial.println((unsigned)HERMOD_USB_CDC.stop_bits);\n"
    "#else\n"
    '    Serial.print(" report_bytes=");\n'
    "    Serial.print((unsigned)HERMOD_HID_REPORT_BYTES);\n"
    '    Serial.print(" descriptor_length=");\n'
    "    Serial.println((unsigned)HERMOD_HID_REPORT_DESCRIPTOR_LENGTH);\n"
    "#endif\n"
    "#endif\n"
)

HERMOD_I2C_PRINT_PLACEHOLDER = (
    "#if HERMOD_I2C_DEVICE_COUNT > 0\n"
    "    for (int index = 0; index < HERMOD_I2C_DEVICE_COUNT; index++) {\n"
    '        printf("i2c device %s kind=%s addr=0x%02X\\n",\n'
    "               HERMOD_I2C_DEVICES[index].block_id, HERMOD_I2C_DEVICES[index].kind,\n"
    "               (unsigned)HERMOD_I2C_DEVICES[index].address);\n"
    "    }\n"
    "#endif\n"
)

HERMOD_I2C_SAMPLE_PLACEHOLDER = (
    "#if HERMOD_I2C_DEVICE_COUNT > 0\n"
    "        hermod_print_frame((unsigned)tick);\n"
    "#endif\n"
)

HERMOD_FRAME_HELPER_PRINTF = (
    "static void hermod_print_frame(unsigned seq) {\n"
    "#if HERMOD_I2C_DEVICE_COUNT > 0\n"
    '    printf("HERMOD_FRAME v1 seq=%u usb=%s product=\\"%s\\" samples=", seq,\n'
    "           HERMOD_USB.usb_class, HERMOD_USB.product_name);\n"
    "    int first = 1;\n"
    "    for (int index = 0; index < HERMOD_I2C_DEVICE_COUNT; index++) {\n"
    '        if (strcmp(HERMOD_I2C_DEVICES[index].kind, "display") == 0) continue;\n'
    '        printf("%s%s=%.2f", first ? "" : ";", HERMOD_I2C_DEVICES[index].kind,\n'
    "               hermod_demo_value(HERMOD_I2C_DEVICES[index].kind, (int)seq));\n"
    "        first = 0;\n"
    "    }\n"
    '    printf("\\n");\n'
    "#else\n"
    "    (void)seq;\n"
    "#endif\n"
    "}\n\n"
)

HERMOD_FRAME_HELPER_SERIAL = (
    "static void hermod_print_frame(unsigned seq) {\n"
    "#if HERMOD_I2C_DEVICE_COUNT > 0\n"
    '    Serial.print("HERMOD_FRAME v1 seq=");\n'
    "    Serial.print(seq);\n"
    '    Serial.print(" usb=");\n'
    "    Serial.print(HERMOD_USB.usb_class);\n"
    '    Serial.print(" product=\\"");\n'
    "    Serial.print(HERMOD_USB.product_name);\n"
    '    Serial.print("\\" samples=");\n'
    "    int first = 1;\n"
    "    for (int index = 0; index < HERMOD_I2C_DEVICE_COUNT; index++) {\n"
    '        if (strcmp(HERMOD_I2C_DEVICES[index].kind, "display") == 0) continue;\n'
    '        if (!first) Serial.print(";");\n'
    "        Serial.print(HERMOD_I2C_DEVICES[index].kind);\n"
    '        Serial.print("=");\n'
    "        Serial.print(hermod_demo_value(HERMOD_I2C_DEVICES[index].kind, (int)seq), 2);\n"
    "        first = 0;\n"
    "    }\n"
    "    Serial.println();\n"
    "#else\n"
    "    (void)seq;\n"
    "#endif\n"
    "}\n\n"
)


def source_for(kind, target, entry, name):
    header = (
        "/* Generated by Hermod (brokkr_generate_firmware). */\n"
        f"/* target={target} entry={entry} */\n"
    )
    if kind == "native-main":
        return (
            header
            + '#include <stdio.h>\n'
            + '#include <string.h>\n'
            + '#include "hermod_board.h"\n'
            + HERMOD_USB_DESCRIPTOR_INCLUDE
            + "\n"
            + "static void hermod_print_pins(void) {\n"
            + "#if HERMOD_PIN_COUNT > 0\n"
            + "    for (int index = 0; index < HERMOD_PIN_COUNT; index++) {\n"
            + '        printf("pin %s -> %s (%s)\\n", HERMOD_PINS[index].pin,\n'
            + "               HERMOD_PINS[index].net, HERMOD_PINS[index].function);\n"
            + "    }\n"
            + "#endif\n"
            + "}\n\n"
            + HERMOD_DEMO_VALUE_PLACEHOLDER
            + HERMOD_FRAME_HELPER_PRINTF
            + "int main(void) {\n"
            + '    printf("Hermod firmware: target=%s pins=%d usb=%d\\n", HERMOD_TARGET, HERMOD_PIN_COUNT, HERMOD_HAS_USB);\n'
            + "#if HERMOD_HAS_USB\n"
            + '    printf("usb_class=%s product=%s\\n", HERMOD_USB.usb_class, HERMOD_USB.product_name);\n'
            + "#endif\n"
            + HERMOD_USB_DESCRIPTOR_PRINTF
            + HERMOD_I2C_PRINT_PLACEHOLDER
            + "    hermod_print_pins();\n"
            + "    for (int tick = 0; tick < 3; tick++) {\n"
            + '        printf("tick %d\\n", tick);\n'
            + HERMOD_I2C_SAMPLE_PLACEHOLDER
            + "    }\n"
            + "    return 0;\n"
            + "}\n"
        )
    if kind == "espidf-main":
        return (
            header
            + "#include <stdio.h>\n"
            + "#include <string.h>\n"
            + '#include "freertos/FreeRTOS.h"\n'
            + '#include "freertos/task.h"\n'
            + '#include "hermod_board.h"\n'
            + HERMOD_USB_DESCRIPTOR_INCLUDE
            + "\n"
            + "static void hermod_print_pins(void) {\n"
            + "#if HERMOD_PIN_COUNT > 0\n"
            + "    for (int index = 0; index < HERMOD_PIN_COUNT; index++) {\n"
            + '        printf("pin %s -> %s (%s)\\n", HERMOD_PINS[index].pin,\n'
            + "               HERMOD_PINS[index].net, HERMOD_PINS[index].function);\n"
            + "    }\n"
            + "#endif\n"
            + "}\n\n"
            + HERMOD_DEMO_VALUE_PLACEHOLDER
            + HERMOD_FRAME_HELPER_PRINTF
            + "void app_main(void) {\n"
            + '    printf("Hermod firmware: target=%s pins=%d usb=%d\\n", HERMOD_TARGET, HERMOD_PIN_COUNT, HERMOD_HAS_USB);\n'
            + "#if HERMOD_HAS_USB\n"
            + '    printf("usb_class=%s product=%s\\n", HERMOD_USB.usb_class, HERMOD_USB.product_name);\n'
            + "#endif\n"
            + HERMOD_USB_DESCRIPTOR_PRINTF
            + HERMOD_I2C_PRINT_PLACEHOLDER
            + "    hermod_print_pins();\n"
            + "    for (unsigned tick = 0;; tick++) {\n"
            + '        printf("tick %u\\n", tick);\n'
            + HERMOD_I2C_SAMPLE_PLACEHOLDER
            + "        vTaskDelay(pdMS_TO_TICKS(1000));\n"
            + "    }\n"
            + "}\n"
        )
    if kind == "arduino-main":
        return (
            header
            + "#include <Arduino.h>\n"
            + "#if HERMOD_HAS_I2C\n"
            + "#include <Wire.h>\n"
            + "#endif\n"
            + '#include "hermod_board.h"\n'
            + HERMOD_USB_DESCRIPTOR_INCLUDE
            + "\n"
            + "static void hermod_print_pins(void) {\n"
            + "#if HERMOD_PIN_COUNT > 0\n"
            + "    for (int index = 0; index < HERMOD_PIN_COUNT; index++) {\n"
            + '        Serial.print("pin ");\n'
            + "        Serial.print(HERMOD_PINS[index].pin);\n"
            + '        Serial.print(" -> ");\n'
            + "        Serial.print(HERMOD_PINS[index].net);\n"
            + '        Serial.print(" (");\n'
            + "        Serial.print(HERMOD_PINS[index].function);\n"
            + '        Serial.println(")");\n'
            + "    }\n"
            + "#endif\n"
            + "}\n\n"
            + HERMOD_DEMO_VALUE_PLACEHOLDER
            + HERMOD_FRAME_HELPER_SERIAL
            + "void setup() {\n"
            + "    Serial.begin(115200);\n"
            + '    Serial.print("Hermod firmware: target=");\n'
            + "    Serial.print(HERMOD_TARGET);\n"
            + '    Serial.print(" pins=");\n'
            + "    Serial.print(HERMOD_PIN_COUNT);\n"
            + '    Serial.print(" usb=");\n'
            + "    Serial.println(HERMOD_HAS_USB);\n"
            + "#if HERMOD_HAS_USB\n"
            + '    Serial.print("usb_class=");\n'
            + "    Serial.print(HERMOD_USB.usb_class);\n"
            + '    Serial.print(" product=");\n'
            + "    Serial.println(HERMOD_USB.product_name);\n"
            + "#endif\n"
            + HERMOD_USB_DESCRIPTOR_SERIAL
            + "#if HERMOD_I2C_DEVICE_COUNT > 0\n"
            + "    for (int index = 0; index < HERMOD_I2C_DEVICE_COUNT; index++) {\n"
            + '        Serial.print("i2c device ");\n'
            + "        Serial.print(HERMOD_I2C_DEVICES[index].block_id);\n"
            + '        Serial.print(" kind=");\n'
            + "        Serial.print(HERMOD_I2C_DEVICES[index].kind);\n"
            + '        Serial.print(" addr=0x");\n'
            + "        Serial.println((unsigned)HERMOD_I2C_DEVICES[index].address, HEX);\n"
            + "    }\n"
            + "#endif\n"
            + "    hermod_print_pins();\n"
            + "#if HERMOD_HAS_I2C\n"
            + "    Wire.begin();\n"
            + "#endif\n"
            + "}\n\n"
            + "void loop() {\n"
            + "    static unsigned long tick = 0;\n"
            + '    Serial.print("tick ");\n'
            + "    Serial.println(tick);\n"
            + "#if HERMOD_I2C_DEVICE_COUNT > 0\n"
            + "    hermod_print_frame((unsigned)tick);\n"
            + "#endif\n"
            + "    tick++;\n"
            + "    delay(1000);\n"
            + "}\n"
        )
    raise ValueError(f"unknown source kind {kind}")


def write_file(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return os.path.getsize(path)


def main() -> int:
    try:
        request = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        fail("INVALID_FIRMWARE_SPEC", f"request is not valid JSON: {exc}")
        return 2
    if not isinstance(request, dict):
        fail("INVALID_FIRMWARE_SPEC", "request must be a JSON object.")
        return 2

    details = {}
    output_dir = request.get("outputDir")
    if not isinstance(output_dir, str) or not output_dir.strip():
        fail("INVALID_FIRMWARE_SPEC", "outputDir must be a non-empty string.", details)
        return 2
    if not os.path.isabs(output_dir):
        fail("INVALID_FIRMWARE_SPEC", "outputDir must be an absolute path.", details)
        return 2
    output_dir = os.path.abspath(output_dir)
    details["outputDir"] = output_dir

    try:
        firmware = read_firmware(request.get("firmware"))
    except ValueError as exc:
        fail("INVALID_FIRMWARE_SPEC", str(exc), details)
        return 2

    target = firmware["target"]
    spec = TARGETS.get(target)
    details["target"] = target
    details["requestedLanguage"] = firmware["language"]
    if spec is None:
        fail(
            "FIRMWARE_TARGET_UNSUPPORTED",
            f"target {target!r} is not supported; choose one of {', '.join(sorted(TARGETS))}.",
            details,
        )
        return 0
    if firmware["language"] not in SUPPORTED_LANGUAGES and not (
        target in ("esp32", "esp32s3") and firmware["language"] == "c"
    ):
        fail(
            "FIRMWARE_LANGUAGE_UNSUPPORTED",
            f"language {firmware['language']!r} is not supported; use c or cpp.",
            details,
        )
        return 0

    entry_language = firmware["language"]
    language_adjusted = False
    if not spec["cLanguage"] and entry_language == "c":
        entry_language = "cpp"
        language_adjusted = True

    environment = request.get("environment")
    if environment is None or (isinstance(environment, str) and environment.strip() == ""):
        environment = target
    if not isinstance(environment, str) or not ENV_NAME.match(environment.strip()):
        fail(
            "INVALID_FIRMWARE_SPEC",
            "environment must match [A-Za-z0-9_.-]+.",
            details,
        )
        return 2
    environment = environment.strip()

    framework = spec["framework"]
    if target in ("esp32", "esp32s3"):
        framework = "espidf" if entry_language == "c" else "arduino"
    entry = firmware["entry"]
    # Keep the manifest entry consistent with the generated language.
    if language_adjusted and entry.endswith(".c"):
        entry = entry[:-2] + ".cpp"
    if not entry.startswith("src/"):
        entry = "src/" + os.path.basename(entry)
    if ".." in entry.split("/") or os.path.isabs(entry):
        fail("INVALID_FIRMWARE_SPEC", "entry must stay inside the project.", details)
        return 2

    if target == "native":
        source_kind = "native-main"
    elif framework == "espidf":
        source_kind = "espidf-main"
    else:
        source_kind = "arduino-main"

    ini_lines = [f"[env:{environment}]", f"platform = {spec['platform']}"]
    if spec["board"] is not None:
        ini_lines.append(f"board = {spec['board']}")
    if framework is not None:
        ini_lines.append(f"framework = {framework}")
    ini_lines.append(f"build_flags = -DHERMOD_TARGET={target}")
    platformio_ini = "\n".join(ini_lines) + "\n"

    manifest = {
        "language": entry_language,
        "target": target,
        "entry": entry,
        "sources": [entry],
    }
    if firmware["mcuRef"] is not None:
        manifest["mcuRef"] = firmware["mcuRef"]
    if firmware["pins"]:
        manifest["pins"] = firmware["pins"]
    if firmware["usb"] is not None:
        manifest["usb"] = firmware["usb"]
    if firmware["i2cDevices"]:
        manifest["i2cDevices"] = firmware["i2cDevices"]

    header_path = "include/hermod_board.h"
    board_header = header_for(
        target, firmware["pins"], firmware["usb"], firmware["i2cDevices"]
    )
    has_i2c = "#define HERMOD_HAS_I2C 1" in board_header
    has_usb = "#define HERMOD_HAS_USB 1" in board_header

    descriptor_header_path = (
        "include/hermod_usb_descriptor.h" if firmware["usb"] is not None else None
    )
    descriptor_header = usb_descriptor_header(firmware["usb"])

    readme = (
        "# Hermod firmware scaffold\n\n"
        f"- target: `{target}`\n"
        f"- environment: `{environment}`\n"
        f"- language: `{entry_language}`"
        + (" (adjusted from C for the Arduino framework)" if language_adjusted else "")
        + f"\n- template: `{source_kind}`\n"
        f"- pin header: `{header_path}` ({len(firmware['pins'])} pin(s))\n"
        + "\nThe generated header declares `HERMOD_TARGET`, `HERMOD_PIN_COUNT`, "
        "`HERMOD_HAS_I2C`, `HERMOD_HAS_USB`, `HERMOD_USB_CLASS`, `HERMOD_USB_PRODUCT`, "
        "`HERMOD_USB`, `HERMOD_I2C_DEVICE_COUNT`, `HERMOD_I2C_DEVICES` and the "
        "`HERMOD_PINS` table from the firmware manifest's pin contract."
        + (
            f" The USB descriptor skeleton targets class `{firmware['usb']['class']}`"
            + (
                f" with product name `{firmware['usb']['productName']}`"
                if "productName" in firmware["usb"]
                else ""
            )
            + "."
            if firmware["usb"] is not None
            else ""
        )
        + "\n\n## USB CDC sample frame protocol\n\n"
        "Each sensor tick prints one line in the stable `hermod-frame@1` format:\n\n"
        "`HERMOD_FRAME v1 seq=<n> usb=<cdc|hid|none> product=\"<name>\" samples=<kind>=<value>;...`\n\n"
        "Display devices are omitted from `samples`; `hermod_board.h` exposes "
        "`HERMOD_FRAME_PROTOCOL` and `HERMOD_USB`. Native and ESP-IDF templates "
        "emit three/free-running frames; the Arduino template emits one per loop.\n"
        + (
            "\nUSB descriptor details live in `include/hermod_usb_descriptor.h`: "
            + (
                "CDC ACM 115200 8N1 line coding (`HERMOD_USB_CDC`)."
                if firmware["usb"]["class"] == "cdc"
                else "a vendor-defined 64-byte input/output HID report descriptor "
                "(`HERMOD_HID_REPORT_DESCRIPTOR`)."
            )
            + "\n"
            if firmware["usb"] is not None
            else ""
        )
        + "\nGenerated deterministically by `brokkr_generate_firmware`; "
        "edit the entry source or regenerate from a changed design spec.\n"
    )

    files = []
    try:
        files.append(("platformio.ini", write_file(os.path.join(output_dir, "platformio.ini"), platformio_ini)))
        files.append((entry, write_file(os.path.join(output_dir, entry), source_for(source_kind, target, entry, target))))
        files.append((header_path, write_file(os.path.join(output_dir, header_path), board_header)))
        files.append(
            (
                "hermod.firmware.json",
                write_file(
                    os.path.join(output_dir, "hermod.firmware.json"),
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                ),
            )
        )
        if descriptor_header_path is not None and descriptor_header is not None:
            files.append(
                (
                    descriptor_header_path,
                    write_file(
                        os.path.join(output_dir, descriptor_header_path), descriptor_header
                    ),
                )
            )
        files.append(("README.md", write_file(os.path.join(output_dir, "README.md"), readme)))
    except OSError as exc:
        fail("FIRMWARE_OUTPUT_FAILED", f"could not write the firmware project: {exc}", details)
        return 0

    details.update(
        {
            "environment": environment,
            "platform": spec["platform"],
            "board": spec["board"],
            "framework": framework,
            "language": entry_language,
            "languageAdjusted": language_adjusted,
            "entry": entry,
            "template": source_kind,
            "header": header_path,
            "manifestPath": os.path.join(output_dir, "hermod.firmware.json"),
            "files": [{"name": name, "bytes": size} for name, size in files[:MAX_FILES]],
            "bytes": sum(size for _, size in files),
            "pinCount": len(firmware["pins"]),
            "mcuRef": firmware["mcuRef"],
            "usb": firmware["usb"],
            "descriptorHeader": descriptor_header_path,
            "usbDescriptor": usb_descriptor_details(firmware["usb"]),
            "i2cDevices": firmware["i2cDevices"],
            "frameProtocol": "hermod-frame@1",
            "features": {
                "i2c": has_i2c,
                "usb": has_usb,
                "usbClass": None if firmware["usb"] is None else firmware["usb"]["class"],
                "i2cDeviceCount": len(firmware["i2cDevices"]),
            },
        }
    )
    evidence = [
        {"kind": "target", "detail": f"{target} -> {spec['platform']} / env {environment}"},
        {"kind": "entry", "detail": f"{entry} ({entry_language})"},
        {"kind": "template", "detail": f"{source_kind}, header {header_path}"},
        {"kind": "files", "detail": f"{len(files)} files, {details['bytes']} bytes"},
    ]
    if firmware["pins"]:
        evidence.append(
            {
                "kind": "pins",
                "detail": f"{len(firmware['pins'])} pin(s) for {firmware['mcuRef'] or 'unassigned MCU'}",
            }
        )
    if firmware["usb"] is not None:
        evidence.append(
            {
                "kind": "usb",
                "detail": f"usb {firmware['usb']['class']}"
                + (
                    f" · {firmware['usb']['productName']}"
                    if "productName" in firmware["usb"]
                    else ""
                ),
            }
        )
    if descriptor_header_path is not None:
        descriptor = usb_descriptor_details(firmware["usb"])
        evidence.append(
            {
                "kind": "usb_descriptor",
                "detail": (
                    f"cdc 115200 8N1 ({descriptor_header_path})"
                    if descriptor["kind"] == "cdc"
                    else f"hid {descriptor['reportBytes']} B report ({descriptor_header_path})"
                ),
            }
        )
    if firmware["i2cDevices"]:
        evidence.append(
            {
                "kind": "i2c",
                "detail": ", ".join(
                    f"{device['kind']}@0x{device['address']:02x}"
                    for device in firmware["i2cDevices"]
                ),
            }
        )
    emit(True, evidence, [], details)
    return 0


if __name__ == "__main__":
    sys.exit(main())
