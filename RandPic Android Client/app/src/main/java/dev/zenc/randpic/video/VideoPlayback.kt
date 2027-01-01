package dev.zenc.randpic.video

import android.content.Context
import androidx.annotation.OptIn
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.Tracks
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.HttpDataSource
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import dev.zenc.randpic.data.VideoEnd
import dev.zenc.randpic.data.ViewerPrefs
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Plays the slideshow's videos, one at a time, with a single player that is reused for all of them.
 *
 * It belongs to the slideshow session rather than to a screen, so rotating the phone doesn't
 * interrupt a video. All members must be used from the main thread.
 */
@OptIn(UnstableApi::class)
class VideoPlayback(
    private val context: Context,
    private val dataSources: CacheDataSource.Factory,
    private val prefs: ViewerPrefs,
    scope: CoroutineScope,
    private val onFinished: () -> Unit,
    private val onLibraryUpdated: () -> Unit
) {
    /** Created with the first video; a playlist of images never pays for a decoder. */
    var player: ExoPlayer? by mutableStateOf(null)
        private set

    /** Whether the video is running or will as soon as enough is loaded: what a pause button reflects. */
    var playing by mutableStateOf(false)
        private set
    var buffering by mutableStateOf(false)
        private set
    var positionMs by mutableLongStateOf(0L)
        private set
    var bufferedMs by mutableLongStateOf(0L)
        private set

    /** 0 until known. */
    var durationMs by mutableLongStateOf(0L)
        private set
    var error: String? by mutableStateOf(null)
        private set
    var muted by mutableStateOf(prefs.videoMuted)
        private set
    var speed by mutableFloatStateOf(1f)
        private set

    /** True while a finger holds the video at double speed. */
    var fast by mutableStateOf(false)
        private set

    private var url: String? = null
    private val stoppedAt = HashMap<String, Long>()
    private var resumeInForeground = false

    init {
        scope.launch {
            while (isActive) {
                if (playing) readPosition()
                delay(POSITION_INTERVAL_MS)
            }
        }
    }

    // ---- which video ---------------------------------------------------------------

    /** Loads a video. One that was left earlier in this slideshow continues where it stopped. */
    fun show(url: String) {
        rememberPosition()
        this.url = url
        error = null
        fast = false
        durationMs = 0
        bufferedMs = 0
        positionMs = stoppedAt[url] ?: 0L
        val player = player ?: createPlayer().also { player = it }
        player.setPlaybackSpeed(speed)
        player.setMediaItem(MediaItem.fromUri(url), positionMs)
        player.playWhenReady = prefs.videoAutoplay
        player.prepare()
    }

    /** The current item is an image: free the connection and the decoder, but keep the player. */
    fun stop() {
        rememberPosition()
        url = null
        error = null
        player?.run {
            stop()
            clearMediaItems()
        }
    }

    fun release() {
        player?.release()
        player = null
    }

    private fun rememberPosition() {
        val url = url ?: return
        val position = player?.currentPosition ?: return
        val nearEnd = durationMs > 0 && position > durationMs - NEAR_END_MS
        if (position > 0 && !nearEnd) stoppedAt[url] = position else stoppedAt.remove(url)
    }

    // ---- controls -------------------------------------------------------------------

    fun togglePlaying() {
        val player = player ?: return
        when {
            player.playbackState == Player.STATE_ENDED -> {
                player.seekTo(0)
                player.play()
            }
            player.playWhenReady -> player.pause()
            else -> player.play()
        }
    }

    fun seekTo(position: Long) {
        val player = player ?: return
        val end = if (durationMs > 0) durationMs else Long.MAX_VALUE
        positionMs = position.coerceIn(0L, end)
        player.seekTo(positionMs)
    }

    fun seekBy(milliseconds: Long) {
        val position = player?.currentPosition ?: return
        seekTo(position + milliseconds)
    }

    /** Applies to the rest of the slideshow; the setting decides how the next one starts. */
    fun mute(on: Boolean) {
        muted = on
        player?.let(::applySound)
    }

    fun nextSpeed() {
        speed = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.size]
        player?.setPlaybackSpeed(speed)
    }

    fun holdFast(on: Boolean) {
        if (on == fast) return
        fast = on
        player?.setPlaybackSpeed(if (on) FAST_SPEED else speed)
    }

    fun retry() {
        error = null
        player?.run {
            prepare()
            play()
        }
    }

    /** Never keep playing out of sight. */
    fun onBackgrounded() {
        resumeInForeground = player?.playWhenReady == true
        player?.pause()
    }

    fun onForegrounded() {
        if (resumeInForeground && url != null) player?.play()
        resumeInForeground = false
    }

    // ---- player ----------------------------------------------------------------------

    private fun createPlayer(): ExoPlayer {
        val loading = DefaultLoadControl.Builder()
            .setBackBuffer(BACK_BUFFER_MS, true) // makes short jumps back instant
            .build()
        val player = ExoPlayer.Builder(context)
            .setMediaSourceFactory(DefaultMediaSourceFactory(dataSources))
            .setLoadControl(loading)
            .setHandleAudioBecomingNoisy(true) // pause when headphones are unplugged
            .build()
        player.repeatMode = if (prefs.videoEnd == VideoEnd.LOOP) Player.REPEAT_MODE_ONE else Player.REPEAT_MODE_OFF
        applySound(player)
        player.addListener(Listener())
        return player
    }

    /** A silent video must not stop the music another app is playing, so it doesn't ask for audio focus. */
    private fun applySound(player: ExoPlayer) {
        val attributes = AudioAttributes.Builder()
            .setUsage(C.USAGE_MEDIA)
            .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE)
            .build()
        player.setAudioAttributes(attributes, !muted)
        player.volume = if (muted) 0f else 1f
    }

    private fun readPosition() {
        val player = player ?: return
        positionMs = player.currentPosition
        bufferedMs = player.bufferedPosition
    }

    private inner class Listener : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) {
            playing = player.playWhenReady && player.playbackState != Player.STATE_ENDED && player.playerError == null
            buffering = player.playbackState == Player.STATE_BUFFERING
            durationMs = player.duration.takeIf { it != C.TIME_UNSET } ?: 0L
            readPosition()
        }

        override fun onPlaybackStateChanged(playbackState: Int) {
            if (playbackState == Player.STATE_ENDED && url != null && prefs.videoEnd == VideoEnd.NEXT) onFinished()
        }

        override fun onTracksChanged(tracks: Tracks) {
            // Without this, a video in an unsupported format would play its sound over a black screen.
            val unsupported = tracks.containsType(C.TRACK_TYPE_VIDEO) && !tracks.isTypeSupported(C.TRACK_TYPE_VIDEO, true)
            if (unsupported) {
                error = PlaybackErrors.UNSUPPORTED
                player?.pause()
            }
        }

        override fun onPlayerError(error: PlaybackException) {
            val status = generateSequence<Throwable>(error) { it.cause }
                .filterIsInstance<HttpDataSource.InvalidResponseCodeException>()
                .firstOrNull()?.responseCode
            if (status == 410) onLibraryUpdated() else this@VideoPlayback.error = PlaybackErrors.describe(error.errorCode, status)
        }
    }

    companion object {
        val SPEEDS = listOf(1f, 1.25f, 1.5f, 2f, 0.5f)
        const val FAST_SPEED = 2f
        private const val POSITION_INTERVAL_MS = 200L
        private const val BACK_BUFFER_MS = 15_000
        private const val NEAR_END_MS = 2_000L
    }
}
