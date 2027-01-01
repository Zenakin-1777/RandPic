package dev.zenc.randpic.session

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import coil3.ImageLoader
import coil3.request.Disposable
import coil3.request.ImageRequest
import coil3.size.Scale
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.Playlist
import dev.zenc.randpic.data.SessionItem
import dev.zenc.randpic.data.ViewerPrefs
import dev.zenc.randpic.network.ApiException
import dev.zenc.randpic.network.ImgServeClient
import dev.zenc.randpic.video.VideoCache
import dev.zenc.randpic.video.VideoPlayback
import dev.zenc.randpic.video.VideoPreloader
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.max
import kotlin.math.min

sealed interface SlideshowState {
    data object Loading : SlideshowState
    data object Ready : SlideshowState
    data class Failed(val message: String) : SlideshowState
}

/**
 * One viewing run over a playlist.
 *
 * The server owns the shuffled order (a "session"); this class only walks it:
 * next = position + 1, back = position - 1. It keeps a few 100-item windows of
 * the list in memory, prefetches upcoming images into Coil's caches and the
 * start of upcoming videos into the video cache, plays the current video, and
 * reports the position back to the server so the run can be resumed later.
 *
 * All members must be used from the main thread.
 */
class SlideshowSession(
    private val client: ImgServeClient,
    private val playlist: Playlist,
    val imageLoader: ImageLoader,
    private val appContext: Context,
    private val prefetchAhead: Int,
    val prefs: ViewerPrefs,
    private val resume: Boolean,
    private val appScope: CoroutineScope, // outlives this session; used to flush the final cursor
    private val onSessionChanged: (String) -> Unit
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    var state: SlideshowState by mutableStateOf(SlideshowState.Loading)
        private set
    var position by mutableLongStateOf(0L)
        private set
    var total by mutableLongStateOf(0L)
        private set
    var current: SessionItem? by mutableStateOf(null)
        private set
    /** One-line message for the UI (e.g. "Library updated"); cleared via [dismissNotice]. */
    var notice: String? by mutableStateOf(null)
        private set

    private val videoSources = VideoCache.dataSourceFactory(appContext, client)
    private val videoPreloader = VideoPreloader(appContext, videoSources, scope, prefs.preloadOnMobileData)
    val video = VideoPlayback(
        context = appContext,
        dataSources = videoSources,
        prefs = prefs,
        scope = scope,
        onFinished = ::next,
        onLibraryUpdated = { reshuffle(LIBRARY_UPDATED) }
    )

    private var sessionId: String = ""
    private val chunks = HashMap<Long, List<SessionItem>>()
    private val inflight = HashMap<String, Disposable>()
    private var viewportW = 0
    private var viewportH = 0
    private var showJob: Job? = null
    private var cursorJob: Job? = null
    private var restarting = false

    fun start() {
        scope.launch {
            try {
                openOrCreate(allowResume = resume)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                state = SlideshowState.Failed(ImgServeClient.friendlyMessage(e))
            }
        }
    }

    fun retry() {
        state = SlideshowState.Loading
        start()
    }

    fun next() = move(+1)
    fun previous() = move(-1)
    fun dismissNotice() { notice = null }
    fun showNotice(text: String) { notice = text }

    fun absoluteUrl(item: SessionItem): String = client.absoluteUrl(item.url)

    fun updateViewport(width: Int, height: Int) {
        if (width == viewportW && height == viewportH) return
        viewportW = width
        viewportH = height
        prefetch()
    }

    /** Stops all work and sends the final position to the server. */
    fun close() {
        val id = sessionId
        val pos = position
        if (id.isNotEmpty() && state == SlideshowState.Ready) {
            appScope.launch(Dispatchers.IO) { runCatching { client.setCursor(id, pos) } }
        }
        inflight.values.forEach { it.dispose() }
        inflight.clear()
        videoPreloader.want(emptyList())
        video.release()
        scope.cancel()
    }

    // ---- navigation --------------------------------------------------------------

    private fun move(delta: Int) {
        if (state != SlideshowState.Ready) return
        val target = position + delta
        if (target < 0) return
        if (target >= total) {
            reshuffle("End of playlist, reshuffled")
            return
        }
        position = target
        refresh()
    }

    private fun reshuffle(message: String) {
        if (restarting) return
        restarting = true
        video.stop()
        scope.launch {
            try {
                notice = message
                openOrCreate(allowResume = false)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                state = SlideshowState.Failed(ImgServeClient.friendlyMessage(e))
            } finally {
                restarting = false
            }
        }
    }

    /** Shows the item at [position], fetching its window first if needed. */
    private fun refresh() {
        showJob?.cancel()
        showJob = scope.launch {
            try {
                val target = position
                var item = itemAt(target)
                if (item == null) {
                    ensureChunk(target / CHUNK)
                    item = itemAt(target)
                }
                if (item != null && position == target) show(item)
                topUpChunks()
                prefetch()
                scheduleCursor()
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiException) {
                if (e.status == 410) reshuffle(LIBRARY_UPDATED)
                else notice = ImgServeClient.friendlyMessage(e)
            } catch (e: Exception) {
                notice = ImgServeClient.friendlyMessage(e)
            }
        }
    }

    /** Makes [item] the current one, and starts or stops the player to match. */
    private fun show(item: SessionItem) {
        if (item == current) return
        current = item
        if (item.media == Media.VIDEO) {
            val url = absoluteUrl(item)
            videoPreloader.cancel(url)
            video.show(url)
        } else {
            video.stop()
        }
    }

    // ---- session lifecycle -------------------------------------------------------------

    private suspend fun openOrCreate(allowResume: Boolean) {
        chunks.clear()
        current = null
        var resumed = false
        val saved = playlist.sessionId
        if (allowResume && saved != null) {
            try {
                val info = client.getSession(saved)
                if (!info.stale && info.total > 0) {
                    sessionId = info.id
                    total = info.total
                    position = info.cursor.coerceIn(0L, info.total - 1)
                    resumed = true
                }
            } catch (e: ApiException) {
                if (e.status != 404 && e.status != 410) throw e // expired or stale: just start fresh
            }
        }
        if (!resumed) {
            val created = client.createSession(playlist.sources)
            sessionId = created.id
            total = created.total
            position = 0
            onSessionChanged(created.id)
        }
        ensureChunk(position / CHUNK)
        state = SlideshowState.Ready
        itemAt(position)?.let(::show)
        topUpChunks()
        prefetch()
    }

    // ---- windows of the shuffled list ----------------------------------------------------

    private fun itemAt(pos: Long): SessionItem? = chunks[pos / CHUNK]?.getOrNull((pos % CHUNK).toInt())

    private suspend fun ensureChunk(index: Long) {
        if (chunks.containsKey(index)) return
        val page = client.items(sessionId, index * CHUNK, CHUNK.toInt())
        chunks[index] = page.items
        if (chunks.size > MAX_CHUNKS) {
            val keepNear = position / CHUNK
            chunks.keys.filter { max(it, keepNear) - min(it, keepNear) > 1 }.forEach { chunks.remove(it) }
        }
    }

    /** Makes sure the windows around the current position (ahead for prefetch, a little behind) are loaded. */
    private suspend fun topUpChunks() {
        val last = total - 1
        val ahead = min(position + prefetchAhead + 1, last) / CHUNK
        val behind = max(position - 2, 0L) / CHUNK
        for (c in linkedSetOf(position / CHUNK, ahead, behind)) ensureChunk(c)
    }

    // ---- prefetch ---------------------------------------------------------------------------

    /**
     * Downloads and decodes upcoming images at screen size so they are in Coil's memory cache
     * when the user taps, and stores the start of the next few videos. Requests outside the new
     * window are cancelled.
     */
    private fun prefetch() {
        if (prefetchAhead == 0 || viewportW == 0 || viewportH == 0 || state != SlideshowState.Ready) return
        val wanted = LinkedHashMap<String, Long>()
        val videos = ArrayList<String>()
        val candidates = (1..prefetchAhead).map { position + it } + listOf(position - 1, position - 2)
        for (p in candidates) {
            if (p < 0 || p >= total) continue
            val item = itemAt(p) ?: continue
            if (item.media == Media.IMAGE) {
                wanted[absoluteUrl(item)] = p
            } else if (p > position && videos.size < VIDEOS_AHEAD) {
                videos += absoluteUrl(item)
            }
        }
        videoPreloader.want(videos)
        inflight.entries.removeAll { (url, handle) ->
            if (url !in wanted) {
                handle.dispose()
                true
            } else {
                handle.isDisposed
            }
        }
        for (url in wanted.keys) {
            if (inflight.containsKey(url)) continue
            val request = ImageRequest.Builder(appContext)
                .data(url)
                .size(viewportW, viewportH)
                .scale(Scale.FIT)
                .build()
            inflight[url] = imageLoader.enqueue(request)
        }
    }

    // ---- server-side cursor --------------------------------------------------------------------

    private fun scheduleCursor() {
        cursorJob?.cancel()
        val pos = position
        val id = sessionId
        cursorJob = scope.launch {
            delay(CURSOR_DEBOUNCE_MS)
            runCatching { client.setCursor(id, pos) }
        }
    }

    private companion object {
        const val CHUNK = 100L
        const val MAX_CHUNKS = 5
        const val CURSOR_DEBOUNCE_MS = 1500L
        const val VIDEOS_AHEAD = 2
        const val LIBRARY_UPDATED = "Library was updated, reshuffled"
    }
}
