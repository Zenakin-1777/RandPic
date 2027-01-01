package dev.zenc.randpic.video

import android.content.Context
import android.net.ConnectivityManager
import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.datasource.cache.CacheWriter
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.io.IOException

/**
 * Stores the first megabytes of upcoming videos, so they start without a pause.
 *
 * Loading whole videos ahead, as is done for images, would waste far too much data on ones that
 * are skipped. Use from the main thread.
 */
@OptIn(UnstableApi::class)
class VideoPreloader(
    context: Context,
    private val dataSources: CacheDataSource.Factory,
    private val scope: CoroutineScope,
    private val allowMobileData: Boolean
) {
    private class Running(val job: Job, val writer: CacheWriter)

    private val connectivity = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private val running = HashMap<String, Running>()

    /** Load the start of these videos and no others. */
    fun want(urls: List<String>) {
        val wanted = if (allowMobileData || !connectivity.isActiveNetworkMetered) urls.toSet() else emptySet()
        running.keys.filter { it !in wanted }.forEach(::cancel)
        wanted.filter { it !in running }.forEach(::start)
    }

    /** Frees a video for the player, which can't write to the cache while a preload does. */
    fun cancel(url: String) {
        running.remove(url)?.let {
            it.writer.cancel()
            it.job.cancel()
        }
    }

    private fun start(url: String) {
        val spec = DataSpec.Builder().setUri(Uri.parse(url)).setLength(PRELOAD_BYTES).build()
        val writer = CacheWriter(dataSources.createDataSource(), spec, null, null)
        val job = scope.launch(Dispatchers.IO) {
            try {
                writer.cache()
            } catch (_: IOException) {
                // Only an optimisation: the player will report a problem that lasts.
            }
        }
        running[url] = Running(job, writer)
    }

    private companion object {
        const val PRELOAD_BYTES = 4L * 1024 * 1024
    }
}
