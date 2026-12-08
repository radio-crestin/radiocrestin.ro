package com.radiocrestin.radio_crestin

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.UiModeManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.embedding.engine.FlutterEngineCache
import io.flutter.plugin.common.MethodChannel
import com.oguzhnatly.flutter_android_auto.FAAConstants
import com.ryanheise.audioservice.AudioServiceActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

class MainActivity : AudioServiceActivity() {

    private val tvChannelScope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    // Snapshot of the launch intent flags taken in onCreate, BEFORE any
    // onNewIntent or setIntent() can replace getIntent(). Used by the
    // "getLaunchSource" method channel so Flutter can suppress autoplay
    // when the cold start originated from the recents list rather than
    // a launcher icon tap.
    private var launchedFromHistory: Boolean = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        launchedFromHistory =
            (intent?.flags ?: 0) and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0
        suppressAudioNotificationOnTv()
        reapplyInsetsOnResize()
    }

    // Before Android 11, Flutter tells the navigation bar from a keyboard by
    // its height against the window's (18%). A window that is edge to edge
    // from its first layout (a launch that began without a screen, see
    // lib/widgets/edge_to_edge.dart) gets its insets before it has a height,
    // so the bar counts as a keyboard: no bottom padding, and the mini player
    // sat under the bar's buttons until the insets came again (moto g7 plus).
    // So they are asked for again whenever the content's height changes, the
    // first layout included.
    private fun reapplyInsetsOnResize() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) return
        val content = findViewById<View>(android.R.id.content) ?: return
        content.addOnLayoutChangeListener { view, _, top, _, bottom, _, oldTop, _, oldBottom ->
            if (bottom - top != oldBottom - oldTop) {
                view.post { view.requestApplyInsets() }
            }
        }
    }

    // On Android TV, pre-create the audio_service notification channel at
    // IMPORTANCE_MIN BEFORE the audio foreground service starts. audio_service
    // creates the channel only if it doesn't already exist, so ours wins: the
    // foreground service (and therefore continuous playback) keeps working, but
    // the ongoing media notification is kept off-screen on TV. We use a TV-only
    // channel id (matching AudioServiceConfig on the Dart side) so this also
    // applies to existing installs — a channel's importance can't be lowered
    // once created. Phones are untouched and keep the normal media notification.
    private fun suppressAudioNotificationOnTv() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        if (!isRunningOnTv()) return
        val channelId = "$packageName.channel.tv"
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (nm.getNotificationChannel(channelId) != null) return
        val channel = NotificationChannel(
            channelId,
            "Radio Crestin",
            NotificationManager.IMPORTANCE_MIN
        ).apply {
            setShowBadge(false)
            lockscreenVisibility = Notification.VISIBILITY_SECRET
            enableLights(false)
            enableVibration(false)
        }
        nm.createNotificationChannel(channel)
    }

    private fun isRunningOnTv(): Boolean {
        val uiModeManager = getSystemService(Context.UI_MODE_SERVICE) as? UiModeManager
        if (uiModeManager?.currentModeType == Configuration.UI_MODE_TYPE_TELEVISION) return true
        return packageManager.hasSystemFeature(PackageManager.FEATURE_LEANBACK) ||
            packageManager.hasSystemFeature("android.software.leanback") ||
            packageManager.hasSystemFeature("android.hardware.type.television")
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        // Cache the engine so CarPlay/Android Auto plugin can reuse it.
        FlutterEngineCache.getInstance()
            .put(FAAConstants.flutterEngineId, flutterEngine)

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "com.radiocrestin.app")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "bringToForeground" -> {
                        val intent = packageManager.getLaunchIntentForPackage(packageName)
                        if (intent != null) {
                            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
                            startActivity(intent)
                        }
                        result.success(true)
                    }
                    // Android TV: the app's own resting screen shows; keep the
                    // screen on so the system screensaver doesn't cover it.
                    "setKeepScreenOn" -> {
                        if (call.arguments == true) {
                            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                        } else {
                            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                        }
                        result.success(null)
                    }
                    "getLaunchSource" -> {
                        result.success(if (launchedFromHistory) "recents" else "launcher")
                    }
                    "restartApp" -> {
                        result.success(null)
                        restartProcess()
                    }
                    "takeAnrReports" -> {
                        tvChannelScope.launch(Dispatchers.IO) {
                            val reports = AnrReports.takeNew(applicationContext)
                            launch(Dispatchers.Main) { result.success(reports) }
                        }
                    }
                    // Android TV: which quality of the fireplace's video to
                    // keep (the codec list takes a moment to read).
                    "videoCapabilities" -> {
                        tvChannelScope.launch(Dispatchers.Default) {
                            val answer = runCatching { VideoCapabilities.of(applicationContext) }
                            launch(Dispatchers.Main) {
                                answer.fold(
                                    { result.success(it) },
                                    { result.error("UNAVAILABLE", it.message, null) },
                                )
                            }
                        }
                    }
                    else -> result.notImplemented()
                }
            }

        // Android TV home screen channels
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "com.radiocrestin.tv_channels")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "syncFavoriteChannel" -> {
                        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
                            result.success(false)
                            return@setMethodCallHandler
                        }
                        val stationsData = call.arguments as? List<*>
                        if (stationsData == null) {
                            result.error("INVALID_ARGS", "Expected list of station maps", null)
                            return@setMethodCallHandler
                        }
                        val stations = stationsData.mapNotNull { item ->
                            val map = item as? Map<*, *> ?: return@mapNotNull null
                            StationDto(
                                slug = map["slug"] as? String ?: return@mapNotNull null,
                                title = map["title"] as? String ?: return@mapNotNull null,
                                thumbnailUrl = map["thumbnailUrl"] as? String,
                                songTitle = map["songTitle"] as? String
                            )
                        }
                        tvChannelScope.launch(Dispatchers.IO) {
                            TvChannelManager(this@MainActivity).syncChannel(stations)
                            launch(Dispatchers.Main) { result.success(true) }
                        }
                    }
                    "deleteChannel" -> {
                        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
                            result.success(false)
                            return@setMethodCallHandler
                        }
                        tvChannelScope.launch(Dispatchers.IO) {
                            TvChannelManager(this@MainActivity).deleteChannel()
                            launch(Dispatchers.Main) { result.success(true) }
                        }
                    }
                    // "Continue watching" (TvWatchNextService)
                    "publishWatchNext" -> {
                        val map = call.arguments as? Map<*, *>
                        val item = map?.let { watchNextDtoOf(it) }
                        if (item == null) {
                            result.error("INVALID_ARGS", "Expected a Watch Next entry", null)
                            return@setMethodCallHandler
                        }
                        tvChannelScope.launch(Dispatchers.IO) {
                            TvChannelManager(this@MainActivity).publishWatchNext(item)
                            launch(Dispatchers.Main) { result.success(true) }
                        }
                    }
                    "removeWatchNext" -> {
                        val id = call.arguments as? String
                        if (id == null) {
                            result.error("INVALID_ARGS", "Expected an entry id", null)
                            return@setMethodCallHandler
                        }
                        tvChannelScope.launch(Dispatchers.IO) {
                            TvChannelManager(this@MainActivity).removeWatchNext(id)
                            launch(Dispatchers.Main) { result.success(true) }
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }

    private fun watchNextDtoOf(map: Map<*, *>): WatchNextDto? = WatchNextDto(
        id = map["id"] as? String ?: return null,
        title = map["title"] as? String ?: return null,
        description = map["description"] as? String,
        posterUrl = map["posterUrl"] as? String,
        isVideo = map["isVideo"] as? Boolean ?: false,
        positionMs = (map["positionMs"] as? Number)?.toLong() ?: return null,
        durationMs = (map["durationMs"] as? Number)?.toLong() ?: return null,
        intentUri = map["intentUri"] as? String ?: return null
    )

    // Opens the app again in a new process, so what applies only when the
    // engine starts (the renderer, see MainApplication) takes effect. The
    // process, not just this screen, has to go: it and its engine outlive
    // the screen while the radio plays.
    private fun restartProcess() {
        val launcher = packageManager.getLaunchIntentForPackage(packageName)?.component ?: return
        startActivity(Intent.makeRestartActivityTask(launcher))
        Runtime.getRuntime().exit(0)
    }

    // BACK on the last screen leaves the app the way Android 12+ leaves a
    // launcher app: to the background, still running. Flutter's default
    // finishes the activity, which tears down the Flutter view and, with it,
    // the radio (Home stops audio once detached). On TV, BACK still exits.
    override fun popSystemNavigator(): Boolean {
        if (isRunningOnTv()) return false
        moveTaskToBack(true)
        return true
    }

    override fun onDestroy() {
        tvChannelScope.cancel()
        super.onDestroy()
    }
}
