package dev.zenc.randpic.video

import android.content.Context
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.database.StandaloneDatabaseProvider
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.datasource.cache.LeastRecentlyUsedCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import androidx.media3.datasource.okhttp.OkHttpDataSource
import dev.zenc.randpic.network.ImgServeClient

/**
 * Downloaded parts of videos on disk, least recently used dropped first.
 *
 * Entries are keyed by URL. It contains the index generation and the ID, so an entry can never
 * come to mean another video. Media3 allows only one [SimpleCache] per folder and process.
 */
@OptIn(UnstableApi::class)
object VideoCache {
    private const val MAX_BYTES = 1024L * 1024 * 1024
    private var cache: SimpleCache? = null

    @Synchronized
    private fun open(context: Context): SimpleCache = cache ?: SimpleCache(
        context.applicationContext.cacheDir.resolve("videos"),
        LeastRecentlyUsedCacheEvictor(MAX_BYTES),
        StandaloneDatabaseProvider(context.applicationContext)
    ).also { cache = it }

    /**
     * Reads from the cache where possible and from the server otherwise. Requests go through the
     * signed client, whose network interceptor gives each of a player's many range requests its
     * own nonce.
     */
    fun dataSourceFactory(context: Context, client: ImgServeClient): CacheDataSource.Factory =
        CacheDataSource.Factory()
            .setCache(open(context))
            .setUpstreamDataSourceFactory(OkHttpDataSource.Factory(client.http))
            // A full disk or damaged cache must not stop playback.
            .setFlags(CacheDataSource.FLAG_IGNORE_CACHE_ON_ERROR)

    /** Deletes everything. Blocks on disk access. */
    fun clear(context: Context) {
        val cache = open(context)
        cache.keys.toList().forEach(cache::removeResource)
    }
}
