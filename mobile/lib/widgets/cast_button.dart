import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:flutter_airplay/flutter_airplay.dart';
import 'package:flutter_chrome_cast/flutter_chrome_cast.dart';
import 'package:get_it/get_it.dart';
import 'package:url_launcher/url_launcher.dart';

import '../services/cast_service.dart';
import '../services/analytics_service.dart';
import '../services/local_network_access.dart';
import '../theme.dart';
import 'bar_icon_button.dart';

// ═══════════════════════════════════════════════════════════════════
// Device picker entry point
// ═══════════════════════════════════════════════════════════════════

/// Opens the device sheet: Chromecast, AirPlay and Bluetooth, TV and car.
///
/// [source] tags the analytics event with the screen that opened it.
void showCastDevicePicker(BuildContext context, {required String source}) {
  final castService = GetIt.instance.isRegistered<CastService>()
      ? GetIt.instance<CastService>()
      : null;
  AnalyticsService.instance.capture('cast_picker_opened', {
    'source': source,
    'device_count': castService?.devices.value.length ?? 0,
  });
  // On iOS the first open starts discovery and with it the Local Network
  // permission prompt, which stays off app launch.
  castService?.onCastButtonTapped();
  _showSheet(context, _DeviceSheet(castService: castService));
}

/// Opens [sheet] from the bottom, on the device sheet's surface.
void _showSheet(BuildContext context, Widget sheet) {
  showModalBottomSheet(
    context: context,
    // The sheet paints its own surface, which follows a theme change while
    // it's open (iOS turning dark at sunset). A color given here is picked
    // once, when the sheet opens.
    backgroundColor: Colors.transparent,
    elevation: 0,
    isScrollControlled: true,
    builder: (_) => _SheetSurface(child: sheet),
  );
}

/// The rounded surface under a device sheet, in the current theme's color.
class _SheetSurface extends StatelessWidget {
  final Widget child;

  const _SheetSurface({required this.child});

  @override
  Widget build(BuildContext context) {
    // A Material, so the rows' ripples show on it.
    return Material(
      color: Theme.of(context).deviceSheetColors.sheet,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      clipBehavior: Clip.antiAlias,
      child: child,
    );
  }
}

// ═══════════════════════════════════════════════════════════════════
// Active route tracking
// ═══════════════════════════════════════════════════════════════════

/// Tracks whether audio plays on a Chromecast or an AirPlay device, and the
/// AirPlay details the device sheet shows (the device's name, and whether
/// iOS sees any nearby).
mixin _CastRouteTracker<T extends StatefulWidget> on State<T> {
  final List<StreamSubscription> _routeSubs = [];

  bool _chromecastCasting = false;
  bool _airPlayActive = false;
  bool _castServiceReady = false;

  /// iOS sees other audio routes nearby (AirPlay or Bluetooth devices).
  bool _airPlayAvailable = false;

  /// The AirPlay device audio plays on ("Dormitor"), when iOS names it.
  String? _airPlayRouteName;

  @override
  void initState() {
    super.initState();
    // Guard the AirPlay singleton access: on some app-store-signed builds the
    // flutter_airplay platform channel can throw during static `instance`
    // resolution before its iOS plugin handler is registered. An unhandled
    // throw here aborts initState, build() never runs, and the whole widget
    // renders as zero-size in release — looks exactly like "the cast button
    // disappeared on TestFlight". The cast picker still opens fine without
    // the live AirPlay state; we just lose the icon-swap when AirPlay is
    // routing.
    if (Platform.isIOS) {
      try {
        final ap = AirPlayRouteState.instance;
        _airPlayActive = ap.isActive;
        _airPlayAvailable = ap.isAvailable;
        _airPlayRouteName = ap.routeName;
        _routeSubs.addAll([
          ap.isActiveStream.listen((v) => _setRoute(() => _airPlayActive = v)),
          ap.isAvailableStream
              .listen((v) => _setRoute(() => _airPlayAvailable = v)),
          ap.routeNameStream
              .listen((v) => _setRoute(() => _airPlayRouteName = v)),
        ]);
      } catch (e, st) {
        debugPrint('$runtimeType: AirPlayRouteState init failed: $e\n$st');
      }
    }
    _watchCastService();
    // CastService registers after the first frame.
    if (!_castServiceReady) {
      Future.delayed(const Duration(seconds: 2), () {
        if (mounted) _watchCastService();
      });
    }
  }

  void _watchCastService() {
    if (_castServiceReady || !GetIt.instance.isRegistered<CastService>()) {
      return;
    }
    _castServiceReady = true;
    final casting = GetIt.instance<CastService>().isCasting;
    // Read now: the stream may replay its value only after the first
    // frame, which would show "not casting" for a frame (the sheet).
    _chromecastCasting = casting.value;
    _routeSubs.add(
        casting.listen((v) => _setRoute(() => _chromecastCasting = v)));
  }

  void _setRoute(VoidCallback change) {
    if (mounted) setState(change);
  }

  @override
  void dispose() {
    for (final s in _routeSubs) { s.cancel(); }
    super.dispose();
  }
}

// ═══════════════════════════════════════════════════════════════════
// Full player cast button
// ═══════════════════════════════════════════════════════════════════

/// Cast button in the full player header, always visible.
///
/// The icon and its color follow the active route (Chromecast, AirPlay or
/// this phone), so the user sees where the audio plays before tapping.
class PlayerCastButton extends StatefulWidget {
  /// Side length of the square tap target, roomier than the 48 minimum
  /// since the header's buttons sit close to the screen edge.
  static const double size = 56;

  /// The icon's size, a little larger than the player's other icons (22 to
  /// 24), so the way to the TV is easy to find.
  static const double iconSize = 28;

  final VoidCallback onPressed;

  const PlayerCastButton({super.key, required this.onPressed});

  @override
  State<PlayerCastButton> createState() => _PlayerCastButtonState();
}

class _PlayerCastButtonState extends State<PlayerCastButton>
    with _CastRouteTracker<PlayerCastButton> {
  @override
  Widget build(BuildContext context) {
    final connected = _chromecastCasting || _airPlayActive;
    final icon = _airPlayActive
        ? Icons.airplay_rounded
        : _chromecastCasting
            ? Icons.cast_connected_rounded
            : Icons.cast_rounded;
    // The lighter/deeper brand pinks keep a clear contrast on the panel.
    final color = !connected
        ? Theme.of(context).colorScheme.onSurface
        : Theme.of(context).brightness == Brightness.dark
            ? AppColors.sleepAccent
            : AppColors.sleepAccentOnLight;
    return SizedBox.square(
      dimension: PlayerCastButton.size,
      child: IconButton(
        onPressed: widget.onPressed,
        tooltip: connected
            ? 'Dispozitiv conectat'
            : 'Transmite pe alt dispozitiv',
        icon: AnimatedSwitcher(
          duration: const Duration(milliseconds: 150),
          child: Icon(icon,
              key: ValueKey(icon),
              size: PlayerCastButton.iconSize,
              color: color),
        ),
      ),
    );
  }
}

// ═══════════════════════════════════════════════════════════════════
// Cast AppBar button
// ═══════════════════════════════════════════════════════════════════

/// App bar indicator, shown only while audio plays on another device.
///
/// Starting a cast lives in the full player (see [PlayerCastButton]). The
/// app bar only surfaces an active Chromecast or AirPlay route, so the user
/// sees where the audio goes and can stop it in one tap.
class CastButton extends StatefulWidget {
  const CastButton({super.key, required this.height});

  /// The height of the app bar, all of which takes the button's touches.
  final double height;

  @override
  State<CastButton> createState() => _CastButtonState();
}

class _CastButtonState extends State<CastButton>
    with _CastRouteTracker<CastButton> {
  bool get _visible => _chromecastCasting || _airPlayActive;

  @override
  void initState() {
    super.initState();
    AnalyticsService.instance.log('cast button init', {
      'platform': Platform.isIOS ? 'ios' : Platform.isAndroid ? 'android' : 'other',
      'visible_initial': _visible,
      'airplay_active': _airPlayActive,
      'cast_service_ready': _castServiceReady,
    });
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 250),
      transitionBuilder: (child, anim) => FadeTransition(
        opacity: anim,
        child: SizeTransition(
          sizeFactor: anim, axis: Axis.horizontal, child: child),
      ),
      child: !_visible
          ? const SizedBox.shrink(key: ValueKey('no'))
          // AirPlay active → button IS the native picker (tap = iOS system sheet)
          : _airPlayActive
              ? _airPlayButton(key: const ValueKey('airplay'))
              : _chromecastButton(key: const ValueKey('chromecast')),
    );
  }

  /// When AirPlay is active, the button itself is the native route picker.
  Widget _airPlayButton({required Key key}) {
    return SizedBox(
      key: key,
      width: BarIconButton.width,
      height: widget.height,
      child: Stack(
        children: [
          const Center(
            child: Icon(Icons.airplay_rounded,
                size: 22, color: AppColors.primary),
          ),
          // Native picker overlay — tap opens iOS system route sheet
          Positioned.fill(
            child: AirPlayRoutePickerView(
              tintColor: Colors.transparent,
              activeTintColor: Colors.transparent,
              backgroundColor: Colors.transparent,
            ),
          ),
        ],
      ),
    );
  }

  /// Opens the device sheet, which shows the connected Chromecast with its
  /// "Deconectare" action.
  Widget _chromecastButton({required Key key}) {
    return BarIconButton(
      key: key,
      icon: Icons.cast_connected_rounded,
      color: AppColors.primary,
      tooltip: 'Dispozitiv conectat',
      height: widget.height,
      onPressed: () => showCastDevicePicker(context, source: 'app_bar'),
    );
  }
}

// ═══════════════════════════════════════════════════════════════════
// Device bottom sheet — live-updating, unified
// ═══════════════════════════════════════════════════════════════════

/// What the sheet's card shows: where the audio plays, or where it can go.
enum _CardContent {
  /// Audio plays on a Chromecast; the card offers to disconnect it.
  chromecast,

  /// Audio plays on an AirPlay device; the card opens iOS's picker.
  airPlay,

  /// Audio plays on this phone; the card lists where it can go.
  devices,
}

/// How the Chromecast scan stands, on the device list's last line.
enum _ScanStatus {
  /// iOS blocks the local network, so no Chromecast can be found.
  blocked,

  /// The scan runs; the devices it finds join the list as they come.
  searching,

  /// The scan ended; the list holds what it found.
  done,

  /// The scan ended without finding any Chromecast.
  empty,
}

class _DeviceSheet extends StatefulWidget {
  final CastService? castService;
  const _DeviceSheet({required this.castService});

  @override
  State<_DeviceSheet> createState() => _DeviceSheetState();
}

class _DeviceSheetState extends State<_DeviceSheet>
    with _CastRouteTracker<_DeviceSheet> {
  /// How long a scan shows as running: mDNS can take up to 15s.
  static const _searchDuration = Duration(seconds: 15);

  final List<StreamSubscription> _subs = [];
  Timer? _searchTimer;

  List<GoogleCastDevice> _devices = [];
  String? _connectedDeviceName;
  bool _searching = true;

  /// iOS Local Network access, which Chromecast discovery needs. `null`
  /// until the native check answers, and on platforms without it.
  LocalNetworkAccess? _localNetwork;
  bool _deniedReported = false;

  _CardContent get _cardContent {
    // A Chromecast plays the stream itself, whatever the phone's route.
    if (_chromecastCasting) return _CardContent.chromecast;
    if (_airPlayActive) return _CardContent.airPlay;
    return _CardContent.devices;
  }

  _ScanStatus get _scanStatus {
    // Retrying won't help until the user allows it in Settings.
    if (_localNetwork == LocalNetworkAccess.denied) return _ScanStatus.blocked;
    if (_searching) return _ScanStatus.searching;
    return _devices.isEmpty ? _ScanStatus.empty : _ScanStatus.done;
  }

  @override
  void initState() {
    super.initState();

    // Listen to live device/state streams so the sheet updates in real-time
    final cs = widget.castService;
    if (cs != null) {
      _devices = cs.devices.value;
      _connectedDeviceName = cs.connectedDeviceName.value;

      // Discovery runs continuously from app init (or from the first
      // cast button tap on iOS) — the sheet just reflects the live
      // device list. Do NOT restart here: on a cold
      // launch the first mDNS announcements usually omit the
      // `_CC1AD845` subtype, so the SDK must TCP-probe each device
      // (~20s). Restarting the scan on every open cancels those
      // in-flight probes and forces the whole cycle to start over,
      // which makes the sheet look empty when devices were seconds
      // away from publishing. Manual refresh is available via the
      // "Caută din nou" button on the card.

      _subs.add(cs.devices.listen((d) {
        if (mounted) setState(() => _devices = d);
      }));
      _subs.add(cs.connectedDeviceName.listen((name) {
        if (mounted) setState(() => _connectedDeviceName = name);
      }));
    }
    _subs.add(LocalNetworkAccessMonitor.watch().listen(_onLocalNetworkAccess));

    _startSearchTimer();
  }

  void _onLocalNetworkAccess(LocalNetworkAccess access) {
    if (!mounted) return;
    final regained = _localNetwork == LocalNetworkAccess.denied &&
        access == LocalNetworkAccess.granted;
    setState(() => _localNetwork = access);
    // The scan found nothing while blocked; run it again now that it can.
    if (regained) _rescan();
    if (access == LocalNetworkAccess.denied && !_deniedReported) {
      _deniedReported = true;
      AnalyticsService.instance.capture('cast_local_network_denied');
    }
  }

  Future<void> _openAppSettings() async {
    AnalyticsService.instance.capture('cast_local_network_settings_opened');
    try {
      await launchUrl(Uri.parse('app-settings:'));
    } catch (e) {
      debugPrint('$runtimeType: opening Settings failed: $e');
    }
  }

  void _startSearchTimer() {
    // A new scan gets its full time, rather than ending with the old one.
    _searchTimer?.cancel();
    _searchTimer = Timer(_searchDuration, () {
      if (mounted) setState(() => _searching = false);
    });
  }

  void _rescan() {
    widget.castService?.restartDiscovery();
    setState(() => _searching = true);
    _startSearchTimer();
  }

  Future<void> _connect(GoogleCastDevice device) async {
    Navigator.of(context).pop();
    await widget.castService?.connectToDevice(device);
  }

  void _disconnect() {
    widget.castService?.disconnect();
    Navigator.of(context).pop();
  }

  @override
  void dispose() {
    _searchTimer?.cancel();
    for (final s in _subs) { s.cancel(); }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final content = _cardContent;
    return SafeArea(
      // Scrolls only when large text makes it taller than the screen.
      child: SingleChildScrollView(
        padding: const EdgeInsets.only(bottom: 8),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const _SheetHeader(),
            _SheetCard(
              contentKey: content,
              child: switch (content) {
                _CardContent.chromecast => _ConnectedChromecast(
                    deviceName: _connectedDeviceName,
                    onDisconnect: _disconnect,
                  ),
                _CardContent.airPlay =>
                  _ConnectedAirPlay(routeName: _airPlayRouteName),
                _CardContent.devices => _DeviceList(
                    devices: _devices,
                    airPlayNearby: _airPlayAvailable,
                    scanStatus: _scanStatus,
                    onConnect: _connect,
                    onRescan: _rescan,
                    onOpenSettings: _openAppSettings,
                  ),
              },
            ),
            const _SectionLabel('SAU'),
            _DeviceRow(
              icon: Icons.tv_rounded,
              title: 'Aplicația pe televizor',
              subtitle: 'Android TV și Apple TV',
              beta: true,
              onTap: () => _showSheet(context, const _TvInstructionsSheet()),
            ),
            _DeviceRow(
              icon: Icons.directions_car_rounded,
              title: 'În mașină',
              subtitle: 'Android Auto și Apple CarPlay',
              onTap: () => _showSheet(context, const _CarInstructionsSheet()),
            ),
          ],
        ),
      ),
    );
  }
}

/// The icon for a Chromecast, from the words in its name and model, in
/// Romanian or English ("Televizor sufragerie", "Nest Audio").
IconData _chromecastIcon(GoogleCastDevice device) {
  final words =
      '${device.friendlyName} ${device.modelName ?? ''}'.toLowerCase();
  bool has(List<String> keys) => keys.any(words.contains);
  // Before the speakers: a "Nest Hub" is a display.
  if (has(const ['display', 'hub'])) return Icons.tablet_rounded;
  if (has(const ['tv', 'televizor', 'television'])) return Icons.tv_rounded;
  if (has(const ['speaker', 'nest', 'home', 'audio', 'boxă', 'boxa',
      'difuzor'])) {
    return Icons.speaker_rounded;
  }
  return Icons.cast_rounded;
}

// ═══════════════════════════════════════════════════════════════════
// Sheet header
// ═══════════════════════════════════════════════════════════════════

/// The drag handle at the top of each device sheet.
class _DragHandle extends StatelessWidget {
  final EdgeInsetsGeometry margin;

  const _DragHandle({this.margin = const EdgeInsets.only(top: 10, bottom: 14)});

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Container(
        width: 36,
        height: 4,
        margin: margin,
        decoration: BoxDecoration(
          color: Theme.of(context).deviceSheetColors.handle,
          borderRadius: BorderRadius.circular(2),
        ),
      ),
    );
  }
}

/// The sheet's title, and the kinds of devices it offers.
class _SheetHeader extends StatelessWidget {
  const _SheetHeader();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const _DragHandle(),
          Text(
            'Ascultă pe alt dispozitiv',
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w700,
              color: theme.colorScheme.onSurface,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            // Android has no AirPlay and Bluetooth row, so no headphones.
            Platform.isIOS
                ? 'Televizor, boxe, căști sau mașină'
                : 'Televizor, boxe sau mașină',
            style: TextStyle(
              fontSize: 14,
              color: theme.deviceSheetColors.textSecondary,
            ),
          ),
        ],
      ),
    );
  }
}

// ═══════════════════════════════════════════════════════════════════
// Sheet card: the device audio plays on, or the device list
// ═══════════════════════════════════════════════════════════════════

/// The sheet's rounded card. It grows and cross-fades as its content
/// changes (a device found, a cast started), so nothing jumps.
class _SheetCard extends StatelessWidget {
  /// Changes when [child] shows something else, which starts the fade.
  final Object contentKey;
  final Widget child;

  const _SheetCard({required this.contentKey, required this.child});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Material(
        color: Theme.of(context).deviceSheetColors.card,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
        clipBehavior: Clip.antiAlias,
        child: AnimatedSize(
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeInOut,
          alignment: Alignment.topCenter,
          child: AnimatedSwitcher(
            duration: const Duration(milliseconds: 250),
            switchInCurve: Curves.easeInOut,
            switchOutCurve: Curves.easeInOut,
            layoutBuilder: (current, previous) => Stack(
              alignment: Alignment.topCenter,
              children: [...previous, if (current != null) current],
            ),
            child: KeyedSubtree(key: ValueKey(contentKey), child: child),
          ),
        ),
      ),
    );
  }
}

/// Where the audio can go, shown at once while the Chromecast scan runs
/// under it: AirPlay first (iOS), then each Chromecast as it is found, and
/// a last line on how the scan stands.
class _DeviceList extends StatelessWidget {
  final List<GoogleCastDevice> devices;
  final bool airPlayNearby;
  final _ScanStatus scanStatus;
  final ValueChanged<GoogleCastDevice> onConnect;
  final VoidCallback onRescan;
  final VoidCallback onOpenSettings;

  const _DeviceList({
    required this.devices,
    required this.airPlayNearby,
    required this.scanStatus,
    required this.onConnect,
    required this.onRescan,
    required this.onOpenSettings,
  });

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _SectionLabel(
          'DISPOZITIVE',
          padding: EdgeInsets.fromLTRB(16, 14, 16, 4),
        ),
        if (Platform.isIOS) _AirPlayRow(devicesNearby: airPlayNearby),
        for (final device in devices)
          _ChromecastRow(
            key: ValueKey(device.deviceID),
            device: device,
            onTap: () => onConnect(device),
          ),
        AnimatedSwitcher(
          duration: const Duration(milliseconds: 250),
          child: _ScanStatusLine(
            key: ValueKey(scanStatus),
            status: scanStatus,
            onRescan: onRescan,
            onOpenSettings: onOpenSettings,
          ),
        ),
      ],
    );
  }
}

/// AirPlay and Bluetooth, first in the device list.
///
/// iOS lists those devices only in its own picker, never to the app, so the
/// row is one entry that opens the picker; [devicesNearby] says when iOS
/// sees some, so the listener knows their Apple TV or HomePod is there.
class _AirPlayRow extends StatelessWidget {
  final bool devicesNearby;

  const _AirPlayRow({required this.devicesNearby});

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        _CardDeviceRow(
          icon: Icons.airplay_rounded,
          title: 'AirPlay și Bluetooth',
          subtitle: devicesNearby
              ? 'Găsite în apropiere · Apple TV, HomePod, căști'
              : 'Apple TV, HomePod, căști, boxe',
          action: 'Alege',
        ),
        const _AirPlayPickerOverlay(source: 'device_list'),
      ],
    );
  }
}

/// A Chromecast the scan found; a tap plays the station on it.
class _ChromecastRow extends StatelessWidget {
  final GoogleCastDevice device;
  final VoidCallback onTap;

  const _ChromecastRow({super.key, required this.device, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return _CardDeviceRow(
      icon: _chromecastIcon(device),
      title: device.friendlyName,
      subtitle: device.modelName,
      action: 'Conectează',
      onTap: onTap,
    );
  }
}

/// A device on the card: its icon in a circle, its name, and a pill that
/// says what a tap on the row does.
class _CardDeviceRow extends StatelessWidget {
  final IconData icon;
  final String title;
  final String? subtitle;
  final String action;

  /// `null` when a native view over the row takes the tap (AirPlay).
  final VoidCallback? onTap;

  const _CardDeviceRow({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.action,
    this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).deviceSheetColors;
    return Semantics(
      button: true,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 12, 10),
          child: Row(
            children: [
              _IconBubble(
                icon: icon,
                background: colors.cardInner,
                color: colors.icon,
              ),
              const SizedBox(width: 14),
              Expanded(child: _RowTexts(title: title, subtitle: subtitle)),
              const SizedBox(width: 8),
              _Pill(action),
            ],
          ),
        ),
      ),
    );
  }
}

/// The pink-on-grey pill at the end of a row ("Conectează", "Schimbă").
class _Pill extends StatelessWidget {
  final String label;

  const _Pill(this.label);

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).deviceSheetColors;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
      decoration: BoxDecoration(
        color: colors.cardInner,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 14,
          fontWeight: FontWeight.w600,
          color: colors.accent,
        ),
      ),
    );
  }
}

/// An invisible AirPlay picker over a row, in a [Stack].
///
/// A tap opens iOS's own list of AirPlay and Bluetooth devices, where the
/// listener connects one, switches to another or comes back to the iPhone.
class _AirPlayPickerOverlay extends StatelessWidget {
  /// Which row opened the picker, for analytics.
  final String source;

  const _AirPlayPickerOverlay({required this.source});

  @override
  Widget build(BuildContext context) {
    return Positioned.fill(
      child: AirPlayRoutePickerView(
        tintColor: Colors.transparent,
        activeTintColor: Colors.transparent,
        backgroundColor: Colors.transparent,
        onShowPickerView: () => AnalyticsService.instance
            .capture('airplay_picker_opened', {'source': source}),
      ),
    );
  }
}

/// The device list's last line: how the Chromecast scan stands, and the
/// button that helps when it found nothing or can't run.
class _ScanStatusLine extends StatelessWidget {
  final _ScanStatus status;
  final VoidCallback onRescan;
  final VoidCallback onOpenSettings;

  const _ScanStatusLine({
    super.key,
    required this.status,
    required this.onRescan,
    required this.onOpenSettings,
  });

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).deviceSheetColors;
    final rescan = _LineButton(label: 'Caută din nou', onPressed: onRescan);
    return switch (status) {
      _ScanStatus.searching => _StatusLine(
          leading: SizedBox.square(
            dimension: 16,
            child: CircularProgressIndicator(
              strokeWidth: 2.5,
              color: colors.spinner,
            ),
          ),
          text: 'Căutăm Chromecast în Wi-Fi…',
        ),
      _ScanStatus.done => _StatusLine(
          leading: Icon(Icons.wifi_rounded, size: 18, color: colors.label),
          text: 'Lipsește un Chromecast?',
          button: rescan,
        ),
      _ScanStatus.empty => _StatusLine(
          leading: Icon(Icons.wifi_rounded, size: 18, color: colors.label),
          text: 'Niciun Chromecast în acest Wi-Fi.',
          button: rescan,
        ),
      _ScanStatus.blocked => _StatusLine(
          leading: Icon(
            Icons.lock_outline_rounded,
            size: 18,
            color: colors.accent,
          ),
          text: 'Chromecast are nevoie de acces la rețeaua locală.',
          button: _LineButton(
            label: 'Setări',
            icon: Icons.north_east_rounded,
            onPressed: onOpenSettings,
          ),
        ),
    };
  }
}

/// A slim line: a small icon where the rows' icons stand, a short text and
/// an optional button.
class _StatusLine extends StatelessWidget {
  final Widget leading;
  final String text;
  final Widget? button;

  const _StatusLine({required this.leading, required this.text, this.button});

  @override
  Widget build(BuildContext context) {
    final button = this.button;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 2, 4, 6),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 48),
        child: Row(
          children: [
            SizedBox(width: 40, child: Center(child: leading)),
            const SizedBox(width: 14),
            Expanded(
              child: Semantics(
                liveRegion: true,
                child: Text(
                  text,
                  style: TextStyle(
                    fontSize: 13,
                    height: 1.35,
                    color: Theme.of(context).deviceSheetColors.textSecondary,
                  ),
                ),
              ),
            ),
            if (button != null) button else const SizedBox(width: 12),
          ],
        ),
      ),
    );
  }
}

/// A pink text button at the end of a status line.
class _LineButton extends StatelessWidget {
  final String label;
  final IconData? icon;
  final VoidCallback onPressed;

  const _LineButton({required this.label, this.icon, required this.onPressed});

  @override
  Widget build(BuildContext context) {
    final icon = this.icon;
    final style = TextButton.styleFrom(
      foregroundColor: Theme.of(context).deviceSheetColors.accent,
      minimumSize: const Size(0, 44),
      padding: const EdgeInsets.symmetric(horizontal: 12),
      textStyle: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
    );
    if (icon == null) {
      return TextButton(onPressed: onPressed, style: style, child: Text(label));
    }
    return TextButton.icon(
      onPressed: onPressed,
      style: style,
      icon: Icon(icon, size: 16),
      iconAlignment: IconAlignment.end,
      label: Text(label),
    );
  }
}

/// The device audio plays on, with [action] to stop or change it.
class _ConnectedDevice extends StatelessWidget {
  final IconData icon;
  final String name;
  final Widget action;

  const _ConnectedDevice({
    required this.icon,
    required this.name,
    required this.action,
  });

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _SectionLabel(
          'CONECTAT',
          padding: EdgeInsets.fromLTRB(16, 14, 16, 6),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 12, 16),
          child: Row(
            children: [
              _IconBubble(
                icon: icon,
                background: AppColors.deviceAction,
                color: Colors.white,
              ),
              const SizedBox(width: 14),
              Expanded(
                child: _RowTexts(
                  title: name,
                  titleWeight: FontWeight.w600,
                  subtitle: 'Se aude acum',
                  subtitleColor: Theme.of(context).deviceSheetColors.accent,
                ),
              ),
              const SizedBox(width: 8),
              action,
            ],
          ),
        ),
      ],
    );
  }
}

/// The Chromecast audio plays on, with the button that stops it.
class _ConnectedChromecast extends StatelessWidget {
  final String? deviceName;
  final VoidCallback onDisconnect;

  const _ConnectedChromecast({
    required this.deviceName,
    required this.onDisconnect,
  });

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).deviceSheetColors;
    return _ConnectedDevice(
      icon: Icons.cast_connected_rounded,
      name: deviceName ?? 'Chromecast',
      action: TextButton(
        onPressed: onDisconnect,
        style: TextButton.styleFrom(
          backgroundColor: colors.cardInner,
          foregroundColor: colors.accent,
          minimumSize: const Size(0, 36),
          padding: const EdgeInsets.symmetric(horizontal: 12),
          shape: const StadiumBorder(),
          textStyle: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
        ),
        child: const Text('Deconectează'),
      ),
    );
  }
}

/// The AirPlay device audio plays on ("Dormitor").
///
/// A tap opens iOS's picker, the only place to switch to another AirPlay
/// device or back to the iPhone: the app can't change the route itself.
class _ConnectedAirPlay extends StatelessWidget {
  final String? routeName;

  const _ConnectedAirPlay({required this.routeName});

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        _ConnectedDevice(
          icon: Icons.airplay_rounded,
          name: routeName ?? 'AirPlay',
          action: const _Pill('Schimbă'),
        ),
        const _AirPlayPickerOverlay(source: 'connected_card'),
      ],
    );
  }
}

// ═══════════════════════════════════════════════════════════════════
// Row widgets
// ═══════════════════════════════════════════════════════════════════

/// A small all-caps label over a group of rows.
class _SectionLabel extends StatelessWidget {
  final String text;
  final EdgeInsetsGeometry padding;

  const _SectionLabel(
    this.text, {
    this.padding = const EdgeInsets.fromLTRB(20, 18, 20, 4),
  });

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: padding,
      child: Semantics(
        header: true,
        child: Text(
          text,
          style: TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            letterSpacing: 0.6,
            color: Theme.of(context).deviceSheetColors.label,
          ),
        ),
      ),
    );
  }
}

/// An icon in a filled circle.
class _IconBubble extends StatelessWidget {
  final IconData icon;
  final Color background;
  final Color color;

  const _IconBubble({
    required this.icon,
    required this.background,
    required this.color,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 40,
      height: 40,
      decoration: BoxDecoration(color: background, shape: BoxShape.circle),
      child: Icon(icon, size: 22, color: color),
    );
  }
}

/// A row's title, with an optional badge after it, and the line under it.
class _RowTexts extends StatelessWidget {
  final String title;
  final String? subtitle;
  final Widget? titleTrailing;
  final FontWeight titleWeight;
  final Color? subtitleColor;

  const _RowTexts({
    required this.title,
    this.subtitle,
    this.titleTrailing,
    this.titleWeight = FontWeight.w500,
    this.subtitleColor,
  });

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final subtitle = this.subtitle;
    final titleTrailing = this.titleTrailing;
    final titleText = Text(
      title,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: TextStyle(
        fontSize: 16,
        fontWeight: titleWeight,
        color: theme.colorScheme.onSurface,
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (titleTrailing == null)
          titleText
        else
          Row(
            children: [
              Flexible(child: titleText),
              const SizedBox(width: 8),
              titleTrailing,
            ],
          ),
        if (subtitle != null && subtitle.isNotEmpty) ...[
          const SizedBox(height: 2),
          Text(
            subtitle,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: 13,
              color: subtitleColor ?? theme.deviceSheetColors.textSecondary,
            ),
          ),
        ],
      ],
    );
  }
}

/// Another way to listen, under "SAU": a tap opens how to set it up.
class _DeviceRow extends StatelessWidget {
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback? onTap;
  final bool beta;

  const _DeviceRow({
    required this.icon,
    required this.title,
    required this.subtitle,
    this.onTap,
    this.beta = false,
  });

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).deviceSheetColors;
    return Semantics(
      button: true,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 9, 16, 9),
          child: Row(
            children: [
              SizedBox(
                width: 40,
                child: Icon(icon, size: 22, color: colors.icon),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: _RowTexts(
                  title: title,
                  subtitle: subtitle,
                  titleTrailing: beta ? const _BetaBadge() : null,
                ),
              ),
              const SizedBox(width: 8),
              Icon(Icons.chevron_right_rounded, size: 20, color: colors.chevron),
            ],
          ),
        ),
      ),
    );
  }
}

/// Small on-brand "BETA" pill used to flag features still in testing.
class _BetaBadge extends StatelessWidget {
  const _BetaBadge();

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).deviceSheetColors;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
        color: colors.beta,
        borderRadius: BorderRadius.circular(6),
      ),
      child: Text(
        'BETA',
        style: TextStyle(
          fontSize: 10,
          fontWeight: FontWeight.w800,
          letterSpacing: 0.6,
          color: colors.accent,
        ),
      ),
    );
  }
}

// ═══════════════════════════════════════════════════════════════════
// TV instructions sheet
// ═══════════════════════════════════════════════════════════════════

class _TvInstructionsSheet extends StatelessWidget {
  const _TvInstructionsSheet();

  @override
  Widget build(BuildContext context) {
    final onSurface = Theme.of(context).colorScheme.onSurface;
    final dim = onSurface.withValues(alpha: 0.6);

    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const _DragHandle(margin: EdgeInsets.only(bottom: 20)),

            const Icon(Icons.tv_rounded, size: 48, color: AppColors.primary),
            const SizedBox(height: 12),
            const _BetaBadge(),
            const SizedBox(height: 12),
            Text('Ascultă Radio Creștin pe televizor',
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 20, fontWeight: FontWeight.w700, color: onSurface)),
            const SizedBox(height: 8),
            Text(
              'Aplicația pentru TV este în versiune beta — instaleaz-o direct '
              'pe televizor pentru cea mai bună experiență.',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 14, color: dim, height: 1.5)),
            const SizedBox(height: 24),

            // Android TV
            _InstructionCard(
              icon: Icons.android_rounded,
              iconColor: Colors.green,
              title: 'Android TV',
              steps: const [
                'Deschide Google Play Store pe televizor',
                'Caută „Radio Creștin"',
                'Apasă „Instalează"',
                'Deschide aplicația și alege stația preferată',
              ],
            ),
            const SizedBox(height: 12),

            // Apple TV
            _InstructionCard(
              icon: Icons.apple_rounded,
              iconColor: onSurface,
              title: 'Apple TV',
              steps: const [
                'Deschide App Store pe Apple TV',
                'Caută „Radio Creștin"',
                'Apasă „Obține" și instalează aplicația',
                'Deschide aplicația și alege stația preferată',
              ],
            ),
          ],
        ),
      ),
    );
  }
}

// ═══════════════════════════════════════════════════════════════════
// Car instructions sheet
// ═══════════════════════════════════════════════════════════════════

class _CarInstructionsSheet extends StatelessWidget {
  const _CarInstructionsSheet();

  @override
  Widget build(BuildContext context) {
    final onSurface = Theme.of(context).colorScheme.onSurface;
    final dim = onSurface.withValues(alpha: 0.6);

    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const _DragHandle(margin: EdgeInsets.only(bottom: 20)),

            const Icon(Icons.directions_car_rounded,
                size: 48, color: AppColors.primary),
            const SizedBox(height: 16),
            Text('Ascultă Radio Creștin în mașină',
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 20, fontWeight: FontWeight.w700, color: onSurface)),
            const SizedBox(height: 8),
            Text(
              'Conectează telefonul la mașină pentru a folosi aplicația pe ecranul de bord.',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 14, color: dim, height: 1.5)),
            const SizedBox(height: 24),

            // Android Auto
            _InstructionCard(
              icon: Icons.android_rounded,
              iconColor: Colors.green,
              title: 'Android Auto',
              steps: const [
                'Conectează telefonul la mașină prin USB sau wireless',
                'Pornește Android Auto pe ecranul mașinii',
                'Deschide secțiunea Audio',
                'Apasă „Radio Creștin" și alege stația',
              ],
            ),
            const SizedBox(height: 12),

            // Apple CarPlay
            _InstructionCard(
              icon: Icons.apple_rounded,
              iconColor: onSurface,
              title: 'Apple CarPlay',
              steps: const [
                'Conectează iPhone-ul la mașină prin USB sau wireless',
                'Pornește CarPlay pe ecranul mașinii',
                'Apasă pictograma „Radio Creștin"',
                'Alege stația și ascultă',
              ],
            ),
            const SizedBox(height: 16),
            Text(
              'Sfat: aplicația trebuie să fie instalată pe acest telefon, iar Android Auto sau CarPlay să fie activat în setările mașinii.',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 12, color: dim, height: 1.5)),
          ],
        ),
      ),
    );
  }
}

class _InstructionCard extends StatelessWidget {
  final IconData icon;
  final Color iconColor;
  final String title;
  final List<String> steps;

  const _InstructionCard({
    required this.icon,
    required this.iconColor,
    required this.title,
    required this.steps,
  });

  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: dark ? Colors.white.withValues(alpha: 0.05)
            : Colors.black.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, size: 20, color: iconColor),
              const SizedBox(width: 8),
              Text(title,
                style: TextStyle(
                  fontSize: 15, fontWeight: FontWeight.w600,
                  color: Theme.of(context).colorScheme.onSurface)),
            ],
          ),
          const SizedBox(height: 10),
          ...steps.asMap().entries.map((e) => Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 20,
                  child: Text('${e.key + 1}.',
                    style: TextStyle(
                      fontSize: 13, fontWeight: FontWeight.w600,
                      color: AppColors.primary)),
                ),
                Expanded(
                  child: Text(e.value,
                    style: TextStyle(
                      fontSize: 13, height: 1.4,
                      color: Theme.of(context).colorScheme.onSurface
                          .withValues(alpha: 0.7))),
                ),
              ],
            ),
          )),
        ],
      ),
    );
  }
}

