import 'package:flutter_chrome_cast/flutter_chrome_cast.dart';
import 'package:radio_crestin/services/cast_service.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// A Chromecast on the network, and the receiver the app casts to, in
/// place of the Cast SDK: no simulator can reach a real one.
///
/// The app's own Cast logic runs on it: what connecting starts, which
/// stream and metadata a LOAD carries, play and pause. Only what leaves
/// the phone is faked: discovery lists [device], a connect connects at
/// once, and a LOAD plays at once.
class FakeCastService extends CastService {
  FakeCastService(SharedPreferences prefs)
      : super(prefs: prefs, deferDiscoveryUntilFirstTap: false);

  /// The one Chromecast on the network.
  static final device = GoogleCastDevice(
    deviceID: 'e2e-chromecast',
    friendlyName: 'Televizor sufragerie',
    modelName: 'Chromecast',
    statusText: null,
    deviceVersion: '1',
    isOnLocalNetwork: true,
    category: 'cast',
    uniqueID: 'e2e-chromecast',
  );

  /// Every LOAD the receiver got, the latest last.
  final List<GoogleCastMediaInformation> loads = [];

  /// What the receiver plays now, if anything.
  GoogleCastMediaInformation? get playing =>
      castPlayerState.value == CastMediaPlayerState.playing
          ? loads.lastOrNull
          : null;

  @override
  Future<void> initialize() async => devices.add([device]);

  @override
  void startDiscovery() {}

  @override
  void restartDiscovery() {}

  @override
  void stopDiscovery() {}

  @override
  Future<GoggleCastMediaStatus?> waitForActiveMediaStatus({
    Duration timeout = const Duration(milliseconds: 800),
  }) async =>
      null;

  @override
  Future<bool> connectToDevice(GoogleCastDevice device) async {
    connectedDeviceName.add(device.friendlyName);
    connectionState.add(GoogleCastConnectState.connected);
    isCasting.add(true);
    return true;
  }

  @override
  Future<void> disconnect() async {
    lastCastSlug = null;
    castPlayerState.add(CastMediaPlayerState.unknown);
    connectedDeviceName.add(null);
    connectionState.add(GoogleCastConnectState.disconnected);
    isCasting.add(false);
  }

  @override
  Future<void> loadOnReceiver(GoogleCastMediaInformation media) async {
    loads.add(media);
    castPlayerState.add(CastMediaPlayerState.playing);
  }

  @override
  Future<void> play() async {
    if (isCasting.value) castPlayerState.add(CastMediaPlayerState.playing);
  }

  @override
  Future<void> pause() async {
    if (isCasting.value) castPlayerState.add(CastMediaPlayerState.paused);
  }

  @override
  Future<void> stop() async {
    if (isCasting.value) castPlayerState.add(CastMediaPlayerState.idle);
  }
}
