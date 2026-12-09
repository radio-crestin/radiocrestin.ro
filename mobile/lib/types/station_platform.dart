import 'dart:io' show Platform;

import 'package:flutter/foundation.dart' show kIsWeb;

import '../tv/tv_platform.dart';

/// A place a station may show, named as in the station's `platforms` from
/// the API (what the station allowed and the admin chose).
enum StationPlatform {
  web('web'),
  ios('ios'),
  carplay('carplay'),
  android('android'),
  androidAuto('android_auto'),
  appleTv('apple_tv'),
  androidTv('android_tv'),
  desktop('desktop');

  const StationPlatform(this.key);

  /// The platform's name in the API.
  final String key;

  /// This device's own screen: the iPhone or iPad app, the Android phone or
  /// tablet app, the Android TV app or the desktop app.
  static StationPlatform get screen {
    if (kIsWeb) return web;
    if (TvPlatform.isDesktop) return desktop;
    if (TvPlatform.isAndroidTV) return androidTv;
    return Platform.isIOS ? ios : android;
  }

  /// The car screen the phone app also lists stations on: CarPlay from an
  /// iPhone, Android Auto from an Android phone.
  ///
  /// Where no car connects (a TV, a computer) it is the device's own
  /// [screen], so its media browser (a TV's voice search) lists what the
  /// screen lists.
  static StationPlatform get car {
    if (kIsWeb || TvPlatform.isTV) return screen;
    return Platform.isIOS ? carplay : androidAuto;
  }
}
