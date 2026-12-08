# Vendored fork of `media_kit_video` 2.0.1

A local copy of [`media_kit_video` 2.0.1](https://pub.dev/packages/media_kit_video), the
newest release, vendored as a path dependency to fix a freeze on Android. Its `example/` and
the headers `pod install` downloads are left out.

## Why

On Android, `AndroidVideoController.setProperty` called `NativePlayer.setProperty`, a
synchronous `mpv_set_property_string`: the calling thread waits until libmpv's core thread
answers. Since Flutter 3.29 that calling thread is Android's main thread.

The controller calls it from `widListener`, each time the picture's surface changes (a video
of another size starts, or the app comes back to the foreground). If libmpv is decoding just
then, its core thread waits in `MediaCodec.dequeueInputBuffer` for the codec, which waits
for the surface to take its frames, which needs the main thread to draw. Both wait forever:
the picture freezes and Android reports the app as not responding. Seen in the e2e tests on
the emulator, switching from one internet video to another (thread dumps taken with
`adb shell debuggerd -b <pid>`).

## The patch: `lib/src/video_controller/android_video_controller/real.dart`

`setProperty` sends mpv's `set` command through `NativePlayer.command`, which uses
`mpv_command_async`: the main thread keeps drawing while libmpv applies it, in the same
order as before.

## Updating

Copy the new release over this folder (without `example/`), apply the patch again, and check
whether upstream (https://github.com/media-kit/media-kit) has fixed it, in which case go back
to the pub.dev package.
