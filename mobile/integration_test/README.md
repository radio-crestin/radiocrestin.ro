# End-to-end tests

The app's only tests. This file explains how to run them, how the harness works, and how to add one.
Open it before you write or debug an e2e test. The rule that there are no unit tests is in
[`CLAUDE.md`](../CLAUDE.md#testing).

## Run

```bash
xcrun simctl list devices booted; adb devices      # find a device id
flutter test integration_test/app_test.dart -d <device id>
flutter test integration_test/app_test.dart -d <device id> --plain-name "pause"   # one test
flutter test integration_test/launch_test.dart -d <device id>   # what a launch does with an older version's data
flutter test integration_test/launch_without_screen_test.dart -d <device id>   # Android: started for the player alone, then opened
flutter test integration_test/play_without_screen_test.dart -d <device id>     # Android: the car's play before a station is chosen
flutter test integration_test/app_test.dart -d <device id> --plain-name "Announcements" --dart-define=E2E_WIDTH=375   # one group, on a 375 px wide screen
flutter test integration_test/tv_test.dart -d <Android TV emulator id>   # Android TV, driven with the remote
flutter test integration_test/start_time_test.dart -d <device id> | grep START   # how long a press takes to play: a report, needs the internet
```

`start_time_test.dart` checks nothing: it prints each press's steps (`[START]`, ms after the press) and the
requests its stream made, then the median per kind of press. Two of its stations play the real origin's HLS
(`FakeRadioServer.relayedHls`), to compare with the Apple TV app on the same stream. Timings mean little on a
loaded machine: run it with nothing else on the device, and compare runs made back to back.

`E2E_WIDTH` lays the app out that many logical pixels wide, for a phone narrower than the simulator
(the iPhone 17 is 402 px wide); the screen's right edge is then left empty.

A run takes about 10 minutes on a simulator, most of it spent listening to audio. Keep the simulator to
yourself during a run: another install on it replaces the app under test.

## How it works

One test file, `app_test.dart`, launches the real app once (a fresh install: no settings, cache or
favorites) and runs every test against it, since its services are app-wide singletons. Each test gets the
app back on its home screen, silent, on a healthy network.

- **`harness/fake_radio_server.dart`** runs inside the test, on the device's loopback. It serves the REST
  API, the live HLS origin, the stations' MP3 servers, images and the internet probes. It answers each
  request on its raw socket, so a test can drop a connection in the middle of a body.
- **`harness/network_conditions.dart`** is the network a test sets, per origin (`api`, `hls`, `mp3`,
  `images`, `internetProbe`): latency, a bandwidth cap, and an outage (`refused`, `silent`,
  `serverError`, `notFound`). The server re-reads it for every 4 KB it sends, so a change hits streams
  already playing.
- **`harness/live_hls.dart`** is a live stream like the origin's: an 11-minute window of 6 s segments
  with program dates. A test can `freeze()` it, as when the origin's encoder dies.
- **`harness/live_video_hls.dart`** is a video HLS as a TV channel's CDN serves it: a master of two
  variants (the high one listed first), each a live window of 1.92 s MPEG-TS segments with a test
  picture and a quiet tone; a video item's is the same, finite. Every segment is one clip
  (`harness/video_media.g.dart`, made by `tool/generate_video_media.sh`), its timestamps moved to its
  place in the stream.
- **`harness/radio_app.dart`** launches the app through `runRadioCrestin` with `AppLaunchOptions` (API
  and probes on the fake server, no PostHog, push or store prompts). It also drives the app through its
  screens (`tapStation`, `tapMiniPlayerButton`, `openFullPlayer`) and checks what a listener hears and
  sees:
  - `expectPlaying`: the station plays. Its position moves for 5 s, its stream was fetched, and the mini
    player shows it with a pause button.
  - `expectSilent`: nothing plays, and the mini player offers to play.
- **`harness/station_catalog.dart`** lists the stations: two TV channels streaming live video, a
  playlist station of two videos, three with HLS and an MP3 fallback, as most real
  stations have, one with only MP3, a playlist station whose only item is a real, public YouTube
  playlist (its test needs the internet, as the YouTube player can't be faked), and a playlist station
  whose item is a 5-minute audio clip, a finite HLS stream it can seek in; its playlist is fetched again
  every 5 s (`playlist_refresh_seconds`), and a test adds an item with `addPlaylistItem`. Beta's song has lyrics, which
  the server serves as the backend does (`/songs/<id>/lyrics/`). Delta played a song every 4 minutes for
  the last 5 hours (`stations-metadata-history`, any window, each song named after its start); the other
  stations have no history.
  It also serves the TV's background pictures (`/background-images/`) as the backend batches a season's:
  two batches of three, the walk's `seed` sent back with the second.
- **`harness/media.g.dart`** holds the audio: tiny, nearly silent AAC and MP3 clips. Regenerate it with
  `tool/generate_media.sh` (needs ffmpeg).
- **`harness/fire_hls_media.g.dart`** holds the streamed fireplace: a 4 s fragmented MP4 and its HLS
  playlist, which reads it by byte range. With `fireplaceStreams` on, the server lists the fire as the
  backend does since it streams (`hls_url`, four `qualities`, each that file) and answers byte ranges;
  `holdsFireVideoDownloads` holds the whole downloads, not the stream. Regenerate it with
  `tool/generate_fire_hls_media.sh` (needs ffmpeg).

## Video

The `Video` group times what a listener waits for after a tap: the video's first frame and its
picture and sound moving (`expectVideoStarts`, from the player's own events), and checks the app
stays responsive meanwhile (`UiStallMeter`). It prints each start (`VIDEO START … opened … first
frame … moving …`). To time real streams too, list them; the video playlist then has them after its
two videos, and the last test plays each:

```bash
flutter test integration_test/app_test.dart -d <device id> --plain-name "Video" \
  --dart-define=E2E_EXTRA_VIDEO_URLS=https://devstreaming-cdn.apple.com/videos/streaming/examples/img_bipbop_adv_example_fmp4/master.m3u8
```

## Launch tests

The app's launch logic runs once per process, and every test in a file shares one, so each launch test has
its own file. `e2eTest(beforeLaunch: ...)` leaves data on the fresh install before the app starts, as an
older version would have: `harness/legacy_graphql_cache.dart` writes the GraphQL cache file 1.6.1 and
earlier kept (`launch_test.dart`), and `harness/ui_stalls.dart` measures how long the UI isolate (Android's
main thread) goes without a turn, the wait that becomes an ANR at 5 s.

`e2eTest(withoutScreen: true)` launches the app as Android does when Bluetooth, Android Auto or its media
controls bind the player's service first: no lifecycle state yet, and frames that nothing shows. The test
waits with `waitForLaunchWithoutScreen()`, acts as the car or a headset with `pressPlayOutsideApp()` and
`pressPauseOutsideApp()`, and opens the app with `showApp()`. `RadioApp.leaveLastStation` (in
`beforeLaunch`) leaves a last station with auto-start on; the tests wait for the server's stations before
anything can start one, as the bundled list streams from the real internet.

## Android TV

`tv_test.dart` runs on an Android TV emulator, where the app opens its TV screen instead of the phone's: the
harness waits for its rows (`TvMainScreen`) in place of the station list. A test acts with the remote:
`pressRemote` and `holdRemote` (with Android's key repeats), `pressRemoteUntil` to move the focus until a
condition holds, `pressCard` to reach a station's card through the rows and press it, and `focusedIn<T>()`
and `focusedLabel` (what TalkBack reads for it) to ask what holds the focus. The "Continue watching" test opens its entry's link as the TV's home screen
does, with an Android VIEW intent (`url_launcher`); that the entry shows in the home screen's **Play Next**
row is checked by hand (`flutter run integration_test/tv_test.dart`, which leaves the app installed, then
Home).

## Not covered yet

- **Other launches**: auto-start from the launcher or the recents list, a link or a widget that opened the
  app. Each needs its own test file, launched with a seeded station cache: a fresh
  install starts a station from the app's bundled list, which streams from the real internet.
- **Edge-to-edge after a launch without a screen.** `withoutScreen` only clears the lifecycle state: the
  harness's activity is still there and answers `SystemChrome`, which Android drops without one (the app
  stayed on its logo in 1.6.0 and 1.6.1). By hand on Android: uninstall, then `adb install` with Bluetooth
  on (the phone's Bluetooth browses the new media app:
  `adb logcat | grep "Start proc.*radio_crestin.*AudioService"`), then open the app. It has to reach the
  stations, with the mini player above the navigation bar.
- **Android's media notification itself.** The tests only report its swipe to the app
  (`swipeAwayNotification()`; a call that pauses the station is `startCall()` and `endCall()`). That only a
  paused player can be swiped away, that it goes 30 minutes after a pause and that it leaves with the app's
  process is Android's doing. By hand: play, pause, Home, `adb shell am kill com.radiocrestin.radio_crestin`;
  `adb shell dumpsys notification | grep "NotificationRecord.*radio_crestin"` then lists nothing.

## Add a test

1. Write it in `app_test.dart` with `e2eTest`, in the group of its flow.
2. Act as the listener does, through the screens. Reach into `app.audio` only to read state for an
   assertion or a failure message.
3. Set the network with `server.conditions.set(Link(...), origins: [...])` or `goOffline()`. The harness
   restores it after the test.
4. Assert with `expectPlaying`, `expectSilent` and `expectAudioAdvances`, never with a fixed wait alone:
   wait for the outcome with `waitFor` and a timeout a listener would accept.
