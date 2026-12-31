import 'package:radio_crestin/app_launch_options.dart';
import 'package:radio_crestin/main.dart';

/// Starts the app for trying a change (`superfactory.yaml`, `dev.app`): on the API named by
/// `--dart-define=API_BASE_URL=…`, the one in `backend/api` running locally, and out of PostHog, push and the
/// store's update prompt. `lib/main.dart` is the app that ships, on the production API.
void main() => runRadioCrestin(
      const AppLaunchOptions(
        apiBaseUrl: String.fromEnvironment(
          'API_BASE_URL',
          defaultValue: 'http://127.0.0.1:20101/api/v1',
        ),
        reportsAnalytics: false,
        registersForPush: false,
        promptsForUpdates: false,
      ),
    );
