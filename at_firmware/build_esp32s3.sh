#!/bin/bash
# Build (and optionally flash) ESP-AT for the ESP32-S3 with the AT interface on SPI.
#
# ESP-AT doesn't support the S3: it is built from source except the AT command
# core, a closed library per chip (esp_at/components/at/lib), and there is no
# S3 one. The S2 has the same Xtensa LX7 core, so this links the S2 library
# into an S3 build. Not supported by Espressif, but it runs (see README).
#
# The build happens in a copy of esp_at (at_firmware/build_esp32s3, git-ignored)
# with a few small changes, so the esp_at submodule stays untouched:
#   - build.py and tools/patch.py: accept esp32s3 as a target
#   - main/interface/spi/Kconfig: allow AT over SPI on the S3
#   - components/at/lib: libesp32s3_at_core.a -> libesp32s2_at_core.a
#   - module ESP32S3-SPI: at_firmware/module_esp32s3-spi plus a row in
#     factory_param_data.csv
# The copy shares esp_at/esp-idf, so run at_firmware/build.sh once first (it
# clones the ESP-IDF this ESP-AT release pins).
#
# Usage:
#   at_firmware/build_esp32s3.sh                 build
#   at_firmware/build_esp32s3.sh flash <port>    build and flash, e.g. /dev/ttyACM0
#   at_firmware/build_esp32s3.sh clean           remove the copy and its build
set -e

here="$(cd "$(dirname "$0")" && pwd)"
src="$(cd "$here/../esp_at" && pwd)"
work="$here/build_esp32s3"
platform="ESP32S3"
module="ESP32S3-SPI"

if [ "$1" = "clean" ]; then
    rm -rf "$work"
    exit 0
fi

if [ ! -f "$src/esp-idf/install.sh" ]; then
    echo "esp_at/esp-idf missing: run at_firmware/build.sh once first" >&2
    exit 1
fi

# Replace exactly one occurrence of $2 by $3 in file $1, or fail.
patch_once() {
    python3 - "$@" <<'PY'
import sys
path, old, new = sys.argv[1:4]
text = open(path).read()
if text.count(old) != 1:
    sys.exit(f"{path}: expected one '{old}', found {text.count(old)}")
open(path, "w").write(text.replace(old, new))
PY
}

if [ ! -d "$work/.git" ]; then
    rm -rf "$work"
    mkdir -p "$work"
    (cd "$src" && tar --exclude=./build --exclude=./esp-idf --exclude=./.venv --exclude=./.git \
        --exclude=./sdkconfig --exclude=./sdkconfig.old -cf - .) | tar -C "$work" -xf -
    ln -s "$src/esp-idf" "$work/esp-idf"
    cd "$work"

    patch_once build.py "'esp32s2']" "'esp32s2', 'esp32s3']"
    patch_once tools/patch.py "'esp32s2']" "'esp32s2', 'esp32s3']"
    patch_once main/interface/spi/Kconfig "IDF_TARGET_ESP32C6 || IDF_TARGET_ESP32C5)" \
        "IDF_TARGET_ESP32C6 || IDF_TARGET_ESP32C5 || IDF_TARGET_ESP32S3)"
    ln -s libesp32s2_at_core.a components/at/lib/libesp32s3_at_core.a
    ln -s libesp32s2_at_core_silence.a components/at/lib/libesp32s3_at_core_silence.a
    cp -r "$here/module_esp32s3-spi" module_config/
    echo "PLATFORM_ESP32S3,$module,\"4MB, Wi-Fi, communicate with MCU via SPI (S2 AT core)\",4,78,-1,1,13,CN,-1,-1,-1,-1,-1,1" \
        >> components/customized_partitions/raw_data/factory_param/factory_param_data.csv

    # build.py reads the git remote and branch
    printf 'esp-idf\nbuild/\n' >> .gitignore
    git init -q
    git remote add origin https://github.com/espressif/esp-at.git
    git add -A
    git -c user.name=build -c user.email=build@localhost commit -q -m "ESP-AT $(git -C "$src" describe --tags 2>/dev/null || echo unknown) for the S3"
fi

cd "$work"

unset IDF_PATH IDF_TOOLS_EXPORT_CMD IDF_PYTHON_ENV_PATH ESP_IDF_VERSION VIRTUAL_ENV

mkdir -p build
cat > build/module_info.json <<JSON
{"platform": "PLATFORM_$platform", "module": "$module", "description": "", "silence": 0}
JSON

./esp-idf/install.sh esp32s3 > /dev/null

# shellcheck disable=SC1091
. ./esp-idf/export.sh > /dev/null

if ! python -c "import xlrd, yaml" 2> /dev/null; then
    python -m pip install -q -r requirements.txt
fi

python build.py build

if [ "$1" = "flash" ]; then
    port="${2:?usage: $0 flash <port>}"
    python build.py -p "$port" flash
fi
