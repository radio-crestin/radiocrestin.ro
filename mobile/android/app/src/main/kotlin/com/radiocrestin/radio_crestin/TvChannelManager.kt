package com.radiocrestin.radio_crestin

import android.content.ContentUris
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.net.Uri
import android.os.Build
import android.util.Log
import androidx.tvprovider.media.tv.PreviewChannel
import androidx.tvprovider.media.tv.PreviewChannelHelper
import androidx.tvprovider.media.tv.PreviewProgram
import androidx.tvprovider.media.tv.TvContractCompat
import androidx.tvprovider.media.tv.WatchNextProgram
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream

data class StationDto(
    val slug: String,
    val title: String,
    val thumbnailUrl: String?,
    val songTitle: String?
)

/**
 * A playlist item or video the listener stopped partway through, for the
 * launcher's "Continue watching" row (Watch Next).
 */
data class WatchNextDto(
    /** Stable per item, so the row keeps one entry for it. */
    val id: String,
    val title: String,
    val description: String?,
    val posterUrl: String?,
    val isVideo: Boolean,
    val positionMs: Long,
    val durationMs: Long,
    /** Opens the app on the item at the position (`radiocrestin://<slug>?item=<id>&t=<s>`). */
    val intentUri: String
)

class TvChannelManager(private val context: Context) {

    companion object {
        private const val TAG = "TvChannelManager"
        private const val CHANNEL_INTERNAL_ID = "radio_crestin_favorites_v1"
        private const val IMAGE_DIR = "tv_channel_images"

        // Posters older versions composed into IMAGE_DIR; swept once per
        // process (a new manager is created for every sync call).
        @Volatile
        private var legacyPostersDeleted = false

        // One Watch Next write at a time (a new manager serves every call):
        // two publishes at once would both miss the stored row and add two.
        private val watchNextLock = Mutex()
    }

    /** The launcher-visible fields of a stored program, diffed before updating. */
    private data class ExistingProgram(
        val id: Long,
        val title: String?,
        val description: String?,
        val posterArtUri: String?
    ) {
        fun differsFrom(program: PreviewProgram): Boolean =
            title != program.title ||
                description != program.description ||
                posterArtUri != program.posterArtUri?.toString()
    }

    private val helper = PreviewChannelHelper(context)
    private val imageDir: File by lazy {
        File(context.filesDir, IMAGE_DIR).apply { mkdirs() }
    }

    /**
     * Synchronize a "Favorite Stations" channel with the given station list.
     * Creates the channel if it doesn't exist, upserts programs, and removes stale ones.
     */
    suspend fun syncChannel(stations: List<StationDto>) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        if (stations.isEmpty()) {
            deleteChannel()
            return
        }

        try {
            val channelId = getOrCreateChannel() ?: return

            val existingPrograms = queryExistingPrograms(channelId)
            val currentSlugs = stations.map { it.slug }.toSet()

            // Insert new programs; update existing ones only when something the
            // launcher shows changed (skips redundant provider writes). The
            // update also migrates posters older versions stored as
            // app-private file:// URIs, which the launcher can't read.
            for (station in stations) {
                try {
                    val program = buildProgram(channelId, station)
                    val existing = existingPrograms[station.slug]
                    if (existing == null) {
                        withContext(Dispatchers.IO) {
                            helper.publishPreviewProgram(program)
                        }
                    } else if (existing.differsFrom(program)) {
                        withContext(Dispatchers.IO) {
                            helper.updatePreviewProgram(existing.id, program)
                        }
                    }
                } catch (e: Exception) {
                    Log.e(TAG, "Failed to upsert program for ${station.slug}", e)
                }
            }

            // Delete programs for stations that no longer exist
            for ((slug, existing) in existingPrograms) {
                if (slug !in currentSlugs) {
                    try {
                        withContext(Dispatchers.IO) {
                            context.contentResolver.delete(
                                TvContractCompat.buildPreviewProgramUri(existing.id),
                                null, null
                            )
                        }
                    } catch (e: Exception) {
                        Log.e(TAG, "Failed to delete program $slug", e)
                    }
                }
            }

            deleteLegacyPosters()
            Log.d(TAG, "Channel synced: ${stations.size} programs")
        } catch (e: SecurityException) {
            Log.e(TAG, "SecurityException - WRITE_EPG_DATA permission missing?", e)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to sync channel", e)
        }
    }

    /**
     * Delete the channel and all its programs.
     */
    suspend fun deleteChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        try {
            val channelId = findExistingChannel() ?: return
            withContext(Dispatchers.IO) {
                context.contentResolver.delete(
                    TvContractCompat.buildChannelUri(channelId),
                    null, null
                )
            }
            Log.d(TAG, "Channel deleted")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to delete channel", e)
        }
    }

    // ── Watch Next ("Continue watching") ────────────────────────────────

    /** The stored Watch Next row of an item, and whether the launcher shows it. */
    private data class StoredWatchNext(val id: Long, val browsable: Boolean)

    /**
     * Puts [item] in the launcher's "Continue watching" row, or moves its
     * entry to the new position. An entry the listener removed from the row
     * comes back only through this, after they played the item again.
     */
    suspend fun publishWatchNext(item: WatchNextDto): Unit = watchNextLock.withLock {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return@withLock
        try {
            val program = buildWatchNext(item)
            val stored = findWatchNext(item.id)
            withContext(Dispatchers.IO) {
                if (stored != null && stored.browsable) {
                    helper.updateWatchNextProgram(program, stored.id)
                } else {
                    // Removed by the listener: a new entry shows again.
                    stored?.let { deleteWatchNextRow(it.id) }
                    helper.publishWatchNextProgram(program)
                }
            }
            Log.d(TAG, "Watch Next: ${item.id} at ${item.positionMs / 1000}s")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to publish Watch Next ${item.id}", e)
        }
    }

    /** Takes [id] out of "Continue watching": it was played to the end. */
    suspend fun removeWatchNext(id: String): Unit = watchNextLock.withLock {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return@withLock
        try {
            val stored = findWatchNext(id) ?: return@withLock
            withContext(Dispatchers.IO) { deleteWatchNextRow(stored.id) }
            Log.d(TAG, "Watch Next: $id removed")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to remove Watch Next $id", e)
        }
    }

    private fun deleteWatchNextRow(rowId: Long) {
        context.contentResolver.delete(
            TvContractCompat.buildWatchNextProgramUri(rowId), null, null
        )
    }

    /** The provider lists only this app's rows. */
    private suspend fun findWatchNext(internalId: String): StoredWatchNext? =
        withContext(Dispatchers.IO) {
            context.contentResolver.query(
                TvContractCompat.WatchNextPrograms.CONTENT_URI,
                arrayOf(
                    TvContractCompat.WatchNextPrograms._ID,
                    TvContractCompat.WatchNextPrograms.COLUMN_INTERNAL_PROVIDER_ID,
                    TvContractCompat.WatchNextPrograms.COLUMN_BROWSABLE
                ),
                null, null, null
            )?.use { cursor ->
                while (cursor.moveToNext()) {
                    if (cursor.getString(1) == internalId) {
                        return@withContext StoredWatchNext(
                            id = cursor.getLong(0),
                            browsable = cursor.getInt(2) == 1
                        )
                    }
                }
                null
            }
        }

    private fun buildWatchNext(item: WatchNextDto): WatchNextProgram {
        // The launcher fetches the poster itself: a URL, never a local file.
        val posterUri = item.posterUrl?.takeIf { it.startsWith("http") }?.let { Uri.parse(it) }
        return WatchNextProgram.Builder()
            .setWatchNextType(TvContractCompat.WatchNextPrograms.WATCH_NEXT_TYPE_CONTINUE)
            .setType(TvContractCompat.WatchNextPrograms.TYPE_CLIP)
            .setTitle(item.title)
            .setDescription(item.description)
            .setPosterArtUri(posterUri)
            .setPosterArtAspectRatio(
                if (item.isVideo) TvContractCompat.WatchNextPrograms.ASPECT_RATIO_16_9
                else TvContractCompat.WatchNextPrograms.ASPECT_RATIO_1_1
            )
            .setLastEngagementTimeUtcMillis(System.currentTimeMillis())
            .setLastPlaybackPositionMillis(item.positionMs.toInt())
            .setDurationMillis(item.durationMs.toInt())
            .setInternalProviderId(item.id)
            .setIntentUri(Uri.parse(item.intentUri))
            .build()
    }

    private suspend fun getOrCreateChannel(): Long? {
        val existing = findExistingChannel()
        if (existing != null) return existing

        return try {
            val logoFile = File(imageDir, "channel_logo.png")
            val logoBitmap = createChannelLogo()
            withContext(Dispatchers.IO) {
                FileOutputStream(logoFile).use { out ->
                    logoBitmap.compress(Bitmap.CompressFormat.PNG, 100, out)
                }
            }

            val channel = PreviewChannel.Builder()
                .setDisplayName("Radio Creștin")
                .setDescription("Posturile tale preferate de radio creștin")
                .setInternalProviderId(CHANNEL_INTERNAL_ID)
                .setLogo(Uri.fromFile(logoFile))
                // The TV provider rejects channels without an app-link intent
                // URI ("Need app link intent uri for channel"). Tapping the
                // channel header opens the app at the launcher; individual
                // programs override with their own per-station deeplink.
                .setAppLinkIntentUri(Uri.parse("radiocrestin://"))
                .build()

            val channelId = withContext(Dispatchers.IO) {
                helper.publishChannel(channel)
            }
            TvContractCompat.requestChannelBrowsable(context, channelId)
            Log.d(TAG, "Channel created with id=$channelId")
            channelId
        } catch (e: Exception) {
            Log.e(TAG, "Failed to create channel", e)
            null
        }
    }

    private suspend fun findExistingChannel(): Long? = withContext(Dispatchers.IO) {
        try {
            val channels = helper.allChannels
            channels.firstOrNull { it.internalProviderId == CHANNEL_INTERNAL_ID }?.id
        } catch (e: Exception) {
            Log.e(TAG, "Failed to query channels", e)
            null
        }
    }

    /**
     * Query all existing programs for a channel, keyed by internalProviderId (the station slug).
     */
    private suspend fun queryExistingPrograms(channelId: Long): Map<String, ExistingProgram> =
        withContext(Dispatchers.IO) {
            val result = mutableMapOf<String, ExistingProgram>()
            try {
                val cursor = context.contentResolver.query(
                    TvContractCompat.PreviewPrograms.CONTENT_URI,
                    arrayOf(
                        TvContractCompat.PreviewPrograms._ID,
                        TvContractCompat.PreviewPrograms.COLUMN_INTERNAL_PROVIDER_ID,
                        TvContractCompat.PreviewPrograms.COLUMN_CHANNEL_ID,
                        TvContractCompat.PreviewPrograms.COLUMN_TITLE,
                        TvContractCompat.PreviewPrograms.COLUMN_SHORT_DESCRIPTION,
                        TvContractCompat.PreviewPrograms.COLUMN_POSTER_ART_URI
                    ),
                    null, null, null
                )
                cursor?.use {
                    while (it.moveToNext()) {
                        val progChannelId = it.getLong(
                            it.getColumnIndexOrThrow(TvContractCompat.PreviewPrograms.COLUMN_CHANNEL_ID)
                        )
                        if (progChannelId == channelId) {
                            val id = it.getLong(
                                it.getColumnIndexOrThrow(TvContractCompat.PreviewPrograms._ID)
                            )
                            val internalId = it.getString(
                                it.getColumnIndexOrThrow(TvContractCompat.PreviewPrograms.COLUMN_INTERNAL_PROVIDER_ID)
                            )
                            if (internalId != null) {
                                result[internalId] = ExistingProgram(
                                    id = id,
                                    title = it.getString(
                                        it.getColumnIndexOrThrow(TvContractCompat.PreviewPrograms.COLUMN_TITLE)
                                    ),
                                    description = it.getString(
                                        it.getColumnIndexOrThrow(TvContractCompat.PreviewPrograms.COLUMN_SHORT_DESCRIPTION)
                                    ),
                                    posterArtUri = it.getString(
                                        it.getColumnIndexOrThrow(TvContractCompat.PreviewPrograms.COLUMN_POSTER_ART_URI)
                                    )
                                )
                            }
                        }
                    }
                }
            } catch (e: Exception) {
                Log.e(TAG, "Failed to query programs", e)
            }
            result
        }

    private fun buildProgram(channelId: Long, station: StationDto): PreviewProgram {
        val intentUri = Uri.parse("radiocrestin://${station.slug}")
        // The launcher (another app) fetches the poster itself, so it must be
        // a URL it can load, never a file in this app's private storage.
        val posterUri = station.thumbnailUrl
            ?.takeIf { it.startsWith("http") }
            ?.let { Uri.parse(it) }

        return PreviewProgram.Builder()
            .setChannelId(channelId)
            .setType(TvContractCompat.PreviewPrograms.TYPE_CLIP)
            .setLive(true)
            .setTitle(station.title)
            // No song line: syncs follow catalog changes only, so it would go
            // stale. Explicit null clears the one older versions stored.
            .setDescription(null)
            .setPosterArtUri(posterUri)
            .setPosterArtAspectRatio(TvContractCompat.PreviewPrograms.ASPECT_RATIO_1_1)
            .setInternalProviderId(station.slug)
            .setIntentUri(intentUri)
            .build()
    }

    /**
     * Delete the composed 16:9 posters older versions cached; nothing reads
     * them anymore. The channel logo (PNG) in the same directory is kept.
     */
    private suspend fun deleteLegacyPosters() {
        if (legacyPostersDeleted) return
        legacyPostersDeleted = true
        withContext(Dispatchers.IO) {
            try {
                imageDir.listFiles()
                    ?.filter { it.name.endsWith(".jpg") }
                    ?.forEach { it.delete() }
            } catch (e: Exception) {
                Log.w(TAG, "Failed to delete legacy posters", e)
            }
        }
    }

    /**
     * Create a simple channel logo bitmap (brand pink with fish icon).
     */
    private fun createChannelLogo(): Bitmap {
        val size = 80
        val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        paint.color = Color.parseColor("#FD0057")
        canvas.drawRoundRect(RectF(0f, 0f, size.toFloat(), size.toFloat()), 12f, 12f, paint)
        return bitmap
    }
}
