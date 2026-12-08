package com.radiocrestin.radio_crestin

import android.content.Context
import android.graphics.Point
import android.hardware.display.DisplayManager
import android.media.MediaCodecInfo
import android.media.MediaCodecInfo.CodecProfileLevel
import android.media.MediaCodecList
import android.media.MediaFormat
import android.os.Build
import android.view.Display

/**
 * What this TV can show and decode, for the fireplace's kept quality
 * (lib/tv/ambient/tv_video_quality.dart): the display's largest mode (a 4K
 * TV draws its interface at 1080p, but its modes go to 3840x2160) and the
 * largest picture a hardware HEVC Main 10 decoder plays at 24 fps.
 */
object VideoCapabilities {

    /** The sizes asked about, largest first, with the HEVC level each needs. */
    private val sizes = listOf(
        Triple(3840, 2160, CodecProfileLevel.HEVCMainTierLevel5),
        Triple(1920, 1080, CodecProfileLevel.HEVCMainTierLevel4),
    )

    private val main10Profiles = setOf(
        CodecProfileLevel.HEVCProfileMain10,
        CodecProfileLevel.HEVCProfileMain10HDR10,
        CodecProfileLevel.HEVCProfileMain10HDR10Plus,
    )

    fun of(context: Context): Map<String, Int> {
        val (displayWidth, displayHeight) = largestDisplayMode(context)
        val (hevcWidth, hevcHeight) = largestHevcMain10() ?: (0 to 0)
        return mapOf(
            "displayWidth" to displayWidth,
            "displayHeight" to displayHeight,
            "hevcMain10Width" to hevcWidth,
            "hevcMain10Height" to hevcHeight,
        )
    }

    /** The largest of the display's modes, the long side first. */
    private fun largestDisplayMode(context: Context): Pair<Int, Int> {
        val manager = context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager
        val display = manager.getDisplay(Display.DEFAULT_DISPLAY) ?: return 0 to 0
        val sizes = mutableListOf<Pair<Int, Int>>()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            sizes += display.mode.let { it.physicalWidth to it.physicalHeight }
            sizes += display.supportedModes.map { it.physicalWidth to it.physicalHeight }
        } else {
            val real = Point()
            @Suppress("DEPRECATION")
            display.getRealSize(real)
            sizes += real.x to real.y
        }
        val largest = sizes.maxByOrNull { (w, h) -> w.toLong() * h } ?: return 0 to 0
        return maxOf(largest.first, largest.second) to minOf(largest.first, largest.second)
    }

    /** The largest of [sizes] a hardware HEVC Main 10 decoder plays, if any. */
    private fun largestHevcMain10(): Pair<Int, Int>? {
        val decoders = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.filter {
            !it.isEncoder && isHardware(it) &&
                it.supportedTypes.any { type -> type.equals(MediaFormat.MIMETYPE_VIDEO_HEVC, true) }
        }
        return sizes.firstOrNull { (width, height, level) ->
            decoders.any { decodesMain10(it, width, height, level) }
        }?.let { (width, height) -> width to height }
    }

    private fun isHardware(info: MediaCodecInfo): Boolean =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            info.isHardwareAccelerated && !info.isAlias
        } else {
            !info.name.startsWith("OMX.google.") && !info.name.startsWith("c2.android.")
        }

    private fun decodesMain10(info: MediaCodecInfo, width: Int, height: Int, level: Int): Boolean {
        val capabilities = try {
            info.getCapabilitiesForType(MediaFormat.MIMETYPE_VIDEO_HEVC)
        } catch (e: IllegalArgumentException) {
            return false
        }
        // Levels grow as flags: Main tier 5 (0x4000) is above any tier of 4.1.
        val main10Level = capabilities.profileLevels
            .filter { it.profile in main10Profiles }
            .maxOfOrNull { it.level } ?: return false
        val video = capabilities.videoCapabilities ?: return false
        return main10Level >= level && video.areSizeAndRateSupported(width, height, 24.0)
    }
}
