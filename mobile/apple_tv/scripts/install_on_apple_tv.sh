#!/bin/bash
# Builds the Apple TV app with development signing and installs it on a
# paired Apple TV. Open it when testing on a real Apple TV: `make install-apple-tv`.
#
# Pair the Apple TV once: on the TV, Settings > Remotes and Devices >
# Remote App and Devices; then in Xcode, Window > Devices and Simulators.
# The first build registers the TV in the team (2KNY2RZVGC) and makes a
# development profile for it.
#
# Usage: install_on_apple_tv.sh [device-udid]   (default: the first paired Apple TV)
set -euo pipefail

cd "$(dirname "$0")/.."
BUNDLE_ID=com.radiocrestinsoftware.radioApp
BUILD_DIR=../build/apple_tv/device

first_paired_apple_tv() {
  local json
  json=$(mktemp)
  xcrun devicectl list devices --json-output "$json" >/dev/null
  /usr/bin/python3 -I - "$json" <<'PY'
import json, sys
devices = json.load(open(sys.argv[1]))["result"]["devices"]
for d in devices:
    hw = d.get("hardwareProperties", {})
    # A real TV may leave "reality" out: anything but a simulator.
    if hw.get("platform") == "tvOS" and hw.get("reality") != "simulated" \
            and d.get("connectionProperties", {}).get("pairingState") == "paired":
        print(hw["udid"])
        break
PY
  rm -f "$json"
}

DEVICE=${1:-$(first_paired_apple_tv)}
if [ -z "$DEVICE" ]; then
  echo "No paired Apple TV. Pair it first (see the top of $0)." >&2
  exit 1
fi
echo "Apple TV: $DEVICE"

# Release code, signed for development: what listeners run, on this TV.
xcodebuild -project RadioCrestinTV.xcodeproj -scheme RadioCrestinTV \
  -configuration Release -destination "platform=tvOS,id=$DEVICE" \
  -derivedDataPath "$BUILD_DIR" \
  -allowProvisioningUpdates -allowProvisioningDeviceRegistration \
  DEVELOPMENT_TEAM=2KNY2RZVGC CODE_SIGN_STYLE=Automatic \
  CODE_SIGN_IDENTITY="Apple Development" \
  PROVISIONING_PROFILE_SPECIFIER="" \
  build | grep -E "error:|warning: .*sign|BUILD (SUCCEEDED|FAILED)" || true

APP="$BUILD_DIR/Build/Products/Release-appletvos/RadioCrestinTV.app"
[ -d "$APP" ] || { echo "Build failed: no $APP" >&2; exit 1; }

xcrun devicectl device install app --device "$DEVICE" "$APP"
xcrun devicectl device process launch --device "$DEVICE" "$BUNDLE_ID"
