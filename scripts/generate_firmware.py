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
    return {
        "language": language.strip().lower(),
        "target": target.strip().lower(),
        "entry": entry.strip(),
        "mcuRef": None if mcu_ref is None or mcu_ref.strip() == "" else mcu_ref.strip(),
        "pins": normalized_pins,
        "usb": normalized_usb,
    }


def c_quote(value):
    return json.dumps(str(value), ensure_ascii=False)


def pin_has_feature(pins, prefix):
    return 1 if any(
        isinstance(pin.get("function"), str)
        and pin["function"].startswith(prefix)
        for pin in pins
    ) else 0


def header_for(target, pins, usb=None):
    has_i2c = pin_has_feature(pins, "i2c.")
    has_usb = pin_has_feature(pins, "usb.")
    usb_class = usb["class"] if usb is not None else "none"
    usb_product = usb.get("productName", "") if usb is not None else ""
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
    ]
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


def source_for(kind, target, entry, name):
    header = (
        "/* Generated by Hermod (brokkr_generate_firmware). */\n"
        f"/* target={target} entry={entry} */\n"
    )
    if kind == "native-main":
        return (
            header
            + '#include <stdio.h>\n'
            + '#include "hermod_board.h"\n\n'
            + "static void hermod_print_pins(void) {\n"
            + "#if HERMOD_PIN_COUNT > 0\n"
            + "    for (int index = 0; index < HERMOD_PIN_COUNT; index++) {\n"
            + '        printf("pin %s -> %s (%s)\\n", HERMOD_PINS[index].pin,\n'
            + "               HERMOD_PINS[index].net, HERMOD_PINS[index].function);\n"
            + "    }\n"
            + "#endif\n"
            + "}\n\n"
            + "int main(void) {\n"
            + '    printf("Hermod firmware: target=%s pins=%d usb=%d\\n", HERMOD_TARGET, HERMOD_PIN_COUNT, HERMOD_HAS_USB);\n'
            + "#if HERMOD_HAS_USB\n"
            + '    printf("usb_class=%s product=%s\\n", HERMOD_USB.usb_class, HERMOD_USB.product_name);\n'
            + "#endif\n"
            + "    hermod_print_pins();\n"
            + "    for (int tick = 0; tick < 3; tick++) {\n"
            + '        printf("tick %d\\n", tick);\n'
            + "    }\n"
            + "    return 0;\n"
            + "}\n"
        )
    if kind == "espidf-main":
        return (
            header
            + "#include <stdio.h>\n"
            + '#include "freertos/FreeRTOS.h"\n'
            + '#include "freertos/task.h"\n'
            + '#include "hermod_board.h"\n\n'
            + "static void hermod_print_pins(void) {\n"
            + "#if HERMOD_PIN_COUNT > 0\n"
            + "    for (int index = 0; index < HERMOD_PIN_COUNT; index++) {\n"
            + '        printf("pin %s -> %s (%s)\\n", HERMOD_PINS[index].pin,\n'
            + "               HERMOD_PINS[index].net, HERMOD_PINS[index].function);\n"
            + "    }\n"
            + "#endif\n"
            + "}\n\n"
            + "void app_main(void) {\n"
            + '    printf("Hermod firmware: target=%s pins=%d usb=%d\\n", HERMOD_TARGET, HERMOD_PIN_COUNT, HERMOD_HAS_USB);\n'
            + "#if HERMOD_HAS_USB\n"
            + '    printf("usb_class=%s product=%s\\n", HERMOD_USB.usb_class, HERMOD_USB.product_name);\n'
            + "#endif\n"
            + "    hermod_print_pins();\n"
            + "    for (unsigned tick = 0;; tick++) {\n"
            + '        printf("tick %u\\n", tick);\n'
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
            + '#include "hermod_board.h"\n\n'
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
            + "    hermod_print_pins();\n"
            + "#if HERMOD_HAS_I2C\n"
            + "    Wire.begin();\n"
            + "#endif\n"
            + "}\n\n"
            + "void loop() {\n"
            + "    static unsigned long tick = 0;\n"
            + '    Serial.print("tick ");\n'
            + "    Serial.println(tick++);\n"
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

    header_path = "include/hermod_board.h"
    board_header = header_for(target, firmware["pins"], firmware["usb"])
    has_i2c = "#define HERMOD_HAS_I2C 1" in board_header
    has_usb = "#define HERMOD_HAS_USB 1" in board_header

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
        "`HERMOD_USB` and the `HERMOD_PINS` table from the firmware manifest's "
        "pin contract."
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
        + "\n\nGenerated deterministically by `brokkr_generate_firmware`; "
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
            "features": {
                "i2c": has_i2c,
                "usb": has_usb,
                "usbClass": None if firmware["usb"] is None else firmware["usb"]["class"],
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
    emit(True, evidence, [], details)
    return 0


if __name__ == "__main__":
    sys.exit(main())
