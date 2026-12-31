#!/usr/bin/env bash
# Runs the app on a headless Android emulator of this worktree's own and reloads it at every change saved in
# mobile/lib: superfactory.yaml's `dev` starts it. The arguments go to `flutter run`. Open it when the app doesn't
# start for a task.
#   scripts/superfactory/dev-app.sh --dds-port $PORT --dart-define=API_BASE_URL=http://127.0.0.1:$((PORT+1))/api/v1
#   scripts/superfactory/dev-app.sh adb exec-out screencap -p >screen.png   # adb on that emulator
#   scripts/superfactory/dev-app.sh stop                                    # stops it: it takes 4 GB
#   kill -USR2 "$(cat mobile/build/run.pid)"                                # starts the app again, for a change in main()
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
fi
adb() { "$sdk/platform-tools/adb" "$@"; }

case "${1:-}" in
  adb) shift && adb "$@" && exit ;;
  stop) adb emu kill && adb kill-server && exit ;;
esac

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
  start=()
  if command -v sf >/dev/null; then start=(sf build --); fi # it waits until the machine has the memory
  echo "dev-app: starting $ANDROID_SERIAL, log in $avd/$name.log"
  ANDROID_HOME=$sdk ANDROID_AVD_HOME=$avd setsid nohup ${start[@]+"${start[@]}"} "$sdk/emulator/emulator" \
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
  touch build/reloaded
  while kill -0 $$ 2>/dev/null; do
    sleep 0.3
    [ -f "$pid" ] && [ -n "$(find lib -name '*.dart' -newer build/reloaded -print -quit)" ] || continue
    touch build/reloaded
    kill -USR1 "$(cat "$pid")" 2>/dev/null || true
  done
) &
exec flutter run -d "$ANDROID_SERIAL" -t integration_test/tool/dev_main.dart --pid-file "$pid" "$@"
