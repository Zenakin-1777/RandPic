package dev.zenc.randpic

import android.app.Application
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.zenc.randpic.data.AppSettings
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.Playlist
import dev.zenc.randpic.data.ViewerPrefs
import dev.zenc.randpic.network.ImgServeClient
import dev.zenc.randpic.network.buildImageLoader
import dev.zenc.randpic.network.clearImageCache
import dev.zenc.randpic.session.SlideshowSession
import dev.zenc.randpic.video.VideoCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.ceil

sealed interface Screen {
    data object SetPassword : Screen
    data object Login : Screen
    data object Home : Screen
    data object Settings : Screen
    data class Editor(val playlistId: String?) : Screen
    data object Slideshow : Screen
}

sealed interface UnlockResult {
    data object Success : UnlockResult
    data object Wrong : UnlockResult
    data class LockedOut(val seconds: Long) : UnlockResult
}

/** Owns navigation, settings and the active slideshow so they survive rotation. */
class AppViewModel(app: Application) : AndroidViewModel(app) {
    val settings = AppSettings(app)

    var screen: Screen by mutableStateOf(if (settings.hasAppPassword()) Screen.Login else Screen.SetPassword)
        private set
    var darkTheme by mutableStateOf(settings.darkTheme)
        private set
    var playlists by mutableStateOf(settings.getPlaylists())
        private set
    var serverUrl by mutableStateOf(settings.serverUrl)
        private set
    var serverConfigured by mutableStateOf(settings.isServerConfigured)
        private set
    var slideshow: SlideshowSession? by mutableStateOf(null)
        private set

    private var backgroundedAt = 0L

    // ---- app lock ----------------------------------------------------------------

    fun setPassword(password: String) {
        viewModelScope.launch {
            withContext(Dispatchers.Default) { settings.setAppPassword(password) }
            screen = Screen.Home
        }
    }

    suspend fun tryUnlock(password: String): UnlockResult {
        val wait = settings.lockoutRemainingMs()
        if (wait > 0) return UnlockResult.LockedOut(ceil(wait / 1000.0).toLong())
        val ok = withContext(Dispatchers.Default) { settings.verifyAppPassword(password) }
        if (ok) {
            settings.clearFailures()
            screen = Screen.Home
            return UnlockResult.Success
        }
        settings.recordFailure()
        val after = settings.lockoutRemainingMs()
        return if (after > 0) UnlockResult.LockedOut(ceil(after / 1000.0).toLong()) else UnlockResult.Wrong
    }

    fun onBackgrounded() {
        backgroundedAt = SystemClock.elapsedRealtime()
        slideshow?.video?.onBackgrounded()
    }

    /** Re-locks the app if it was in the background for longer than [LOCK_AFTER_MS]. */
    fun onForegrounded() {
        val away = SystemClock.elapsedRealtime() - backgroundedAt
        val unlocked = screen != Screen.Login && screen != Screen.SetPassword
        if (backgroundedAt != 0L && unlocked && settings.hasAppPassword() && away > LOCK_AFTER_MS) {
            closeSlideshow()
            screen = Screen.Login
        }
        slideshow?.video?.onForegrounded()
    }

    fun resetEverything() {
        closeSlideshow()
        settings.clearAll()
        clearDownloads()
        playlists = emptyList()
        serverUrl = ""
        serverConfigured = false
        darkTheme = settings.darkTheme
        screen = Screen.SetPassword
    }

    // ---- navigation ----------------------------------------------------------------

    fun goHome() { screen = Screen.Home }
    fun openSettings() { screen = Screen.Settings }
    fun openEditor(playlistId: String?) { screen = Screen.Editor(playlistId) }

    // ---- settings ----------------------------------------------------------------------

    fun saveSettings(url: String, secret: String, dark: Boolean, prefetchAhead: Int, viewer: ViewerPrefs) {
        settings.serverUrl = url
        settings.setSecret(secret)
        settings.darkTheme = dark
        settings.prefetchAhead = prefetchAhead
        settings.viewer = viewer
        serverUrl = settings.serverUrl
        serverConfigured = settings.isServerConfigured
        darkTheme = dark
        screen = Screen.Home
    }

    fun currentSecret(): String = settings.getSecret()
    fun currentPrefetch(): Int = settings.prefetchAhead
    fun currentViewer(): ViewerPrefs = settings.viewer

    /** Deletes all images and videos downloaded to this phone. They are fetched again when needed. */
    fun clearDownloads(onDone: () -> Unit = {}) {
        val app = getApplication<Application>()
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                runCatching { clearImageCache(app) }
                runCatching { VideoCache.clear(app) }
            }
            onDone()
        }
    }

    fun newClient(): ImgServeClient? =
        if (settings.isServerConfigured) ImgServeClient(settings.serverUrl, settings.getSecret()) else null

    // ---- playlists -----------------------------------------------------------------------

    fun playlistById(id: String?): Playlist? = playlists.firstOrNull { it.id == id }

    fun savePlaylist(playlist: Playlist) {
        // A changed playlist must not resume an old session built from different sources.
        val toSave = playlist.copy(sessionId = null)
        val exists = playlists.any { it.id == toSave.id }
        playlists = if (exists) playlists.map { if (it.id == toSave.id) toSave else it } else playlists + toSave
        settings.savePlaylists(playlists)
        screen = Screen.Home
    }

    fun deletePlaylist(playlist: Playlist) {
        playlists = playlists.filter { it.id != playlist.id }
        settings.savePlaylists(playlists)
        val sid = playlist.sessionId
        val client = newClient()
        if (sid != null && client != null) { // best effort: free the server-side list
            viewModelScope.launch(Dispatchers.IO) { runCatching { client.deleteSession(sid) } }
        }
    }

    // ---- slideshow -----------------------------------------------------------------------

    fun play(playlist: Playlist, resume: Boolean) {
        val client = newClient() ?: return
        closeSlideshow()
        val app = getApplication<Application>()
        slideshow = SlideshowSession(
            client = client,
            playlist = playlist,
            imageLoader = buildImageLoader(app, client),
            appContext = app,
            prefetchAhead = settings.prefetchAhead,
            prefs = settings.viewer,
            resume = resume,
            appScope = viewModelScope,
            onSessionChanged = { sid -> rememberSession(playlist.id, sid) }
        ).also { it.start() }
        screen = Screen.Slideshow
    }

    fun exitSlideshow() {
        closeSlideshow()
        screen = Screen.Home
    }

    /** Turning the volume up means wanting to hear something, so it also unmutes the current video. */
    fun onVolumeUp() {
        val session = slideshow ?: return
        if (session.current?.media == Media.VIDEO && session.video.muted) session.video.mute(false)
    }

    private fun closeSlideshow() {
        slideshow?.close()
        slideshow = null
    }

    private fun rememberSession(playlistId: String, sessionId: String) {
        playlists = playlists.map { if (it.id == playlistId) it.copy(sessionId = sessionId) else it }
        settings.savePlaylists(playlists)
    }

    override fun onCleared() {
        slideshow?.close()
        super.onCleared()
    }

    private companion object {
        const val LOCK_AFTER_MS = 2 * 60_000L
    }
}
