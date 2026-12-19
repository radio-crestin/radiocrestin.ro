import 'dart:io' show Platform;

import 'package:flutter/foundation.dart' show kIsWeb;

import '../tv/tv_platform.dart';

/// A place a station may show, named as in the station's `platforms` from
/// the API. CarPlay, Android Auto and the phone's media browser are part of
/// the phone app: they show its stations.
enum StationPlatform {
  web('web'),
  ios('ios'),
  android('android'),
  appleTv('apple_tv'),
  androidTv('android_tv'),
  desktop('desktop');

  const StationPlatform(this.key);

  /// The platform's name in the API.
  final String key;

  /// This app's platform: the iPhone or iPad app, the Android phone or
  /// tablet app, the Android TV app or the desktop app.
  static StationPlatform get screen {
    if (kIsWeb) return web;
    if (TvPlatform.isDesktop) return desktop;
    if (TvPlatform.isAndroidTV) return androidTv;
    return Platform.isIOS ? ios : android;
  }
}
