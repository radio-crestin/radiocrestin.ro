#!/usr/bin/env bash
# Runs the app on a headless Android emulator of this worktree's own and reloads it at every change saved in
# mobile/lib: superfactory.yaml's `dev` starts it, through `sf build` (the machine's queue: it takes about 10 GB). The
# arguments go to `flutter run`. The emulator stops with it. Open it when the app doesn't start for a task.
# With the two variables it prints, `adb` reaches the emulator: adb exec-out screencap -p >screen.png
# A change in main() needs the app started again: kill -USR2 "$(cat mobile/build/run.pid)"
# $ANDROID_SERIAL, when set, names another device to use instead.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

port=${PORT:?the first of this worktree\'s ports}
sdk=$(sed -n 's/^sdk.dir=//p' mobile/android/local.properties) # the one worktree-install.sh found
image=system-images/android-34/google_apis/x86_64              # the one linux.sh installs
name=radiocrestin-$(basename "$PWD")
avd=${ANDROID_AVD_HOME:-$HOME/.android/avd}
if [ -z "${ANDROID_SERIAL:-}" ]; then
  # An adb server of our own: another task that restarts the shared one would cut this app's connection.
  export ANDROID_ADB_SERVER_PORT=$((port + 8))
  # The worktree's ports (10 each) choose the emulator's, an even one from 5554 to 5680.
  export ANDROID_SERIAL=emulator-$((5554 + port / 10 % 64 * 2))
  echo "dev-app: export ANDROID_ADB_SERVER_PORT=$ANDROID_ADB_SERVER_PORT ANDROID_SERIAL=$ANDROID_SERIAL"
fi
adb() { "$sdk/platform-tools/adb" "$@"; }

if [ "$(adb get-state 2>/dev/null)" != device ]; then
  mkdir -p "$avd/$name.avd"
  printf 'avd.ini.encoding=UTF-8\npath=%s\ntarget=android-34\n' "$avd/$name.avd" >"$avd/$name.ini"
  cat >"$avd/$name.avd/config.ini" <<CONFIG
avd.ini.encoding=UTF-8
AvdId=$name
abi.type=x86_64
hw.cpu.arch=x86_64
hw.cpu.ncore=4
hw.ramSize=3072
hw.lcd.width=1080
hw.lcd.height=2400
hw.lcd.density=420
hw.gpu.enabled=yes
disk.dataPartition.size=4G
image.sysdir.1=$image/
tag.id=google_apis
CONFIG
  echo "dev-app: starting $ANDROID_SERIAL, log in $avd/$name.log"
  trap 'adb emu kill >/dev/null 2>&1; adb kill-server' EXIT
  ANDROID_HOME=$sdk ANDROID_AVD_HOME=$avd "$sdk/emulator/emulator" \
    -avd "$name" -port "${ANDROID_SERIAL#emulator-}" -no-window -no-audio -no-boot-anim -no-snapshot \
    -gpu swiftshader_indirect >"$avd/$name.log" 2>&1 </dev/null &
fi
for i in $(seq 181); do
  [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break
  [ "$i" -lt 181 ] || { echo "dev-app: $ANDROID_SERIAL didn't start: see $avd/$name.log" >&2; exit 1; }
  sleep 1
done
adb reverse "tcp:$((port + 1))" "tcp:$((port + 1))" >/dev/null # the API's port, on the device too

cd mobile
mkdir -p build
pid=build/run.pid
rm -f "$pid"
# Hot reload at each save, once the app runs (flutter writes the pid file then) and as long as this script does.
(
  touch build/seen
  while sleep 0.3 && kill -0 $$ 2>/dev/null; do
    touch build/seen.next # before looking, so a save meanwhile counts for the next round
    [ -f "$pid" ] && [ -n "$(find lib -name '*.dart' -newer build/seen -print -quit)" ] || continue
    mv build/seen.next build/seen
    kill -USR1 "$(cat "$pid")" 2>/dev/null || true
    sleep 2 # flutter ignores the signal while it still reloads
  done
) &
flutter run -d "$ANDROID_SERIAL" -t integration_test/tool/dev_main.dart --pid-file "$pid" "$@"
