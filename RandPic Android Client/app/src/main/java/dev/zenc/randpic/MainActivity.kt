package dev.zenc.randpic

import android.os.Bundle
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import dev.zenc.randpic.ui.screens.HomeScreen
import dev.zenc.randpic.ui.screens.LoginScreen
import dev.zenc.randpic.ui.screens.PlaylistEditorScreen
import dev.zenc.randpic.ui.screens.SetPasswordScreen
import dev.zenc.randpic.ui.screens.SettingsScreen
import dev.zenc.randpic.ui.screens.SlideshowScreen
import dev.zenc.randpic.ui.theme.RandPicTheme

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            RandPicTheme(darkTheme = vm.darkTheme) {
                Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                    AppRoot(vm)
                }
            }
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_VOLUME_UP) vm.onVolumeUp()
        return super.onKeyDown(keyCode, event)
    }
}

@Composable
private fun AppRoot(vm: AppViewModel) {
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { vm.onBackgrounded() }
    LifecycleEventEffect(Lifecycle.Event.ON_START) { vm.onForegrounded() }

    val screen = vm.screen
    BackHandler(enabled = screen is Screen.Settings || screen is Screen.Editor) { vm.goHome() }

    Crossfade(targetState = screen, animationSpec = tween(180), label = "screen") { target ->
        when (target) {
            Screen.SetPassword -> SetPasswordScreen(onPasswordSet = vm::setPassword)
            Screen.Login -> LoginScreen(onSubmit = vm::tryUnlock, onReset = vm::resetEverything)
            Screen.Home -> HomeScreen(
                playlists = vm.playlists,
                serverConfigured = vm.serverConfigured,
                onOpenSettings = vm::openSettings,
                onCreate = { vm.openEditor(null) },
                onPlay = { vm.play(it, resume = true) },
                onReshuffle = { vm.play(it, resume = false) },
                onEdit = { vm.openEditor(it.id) },
                onDelete = vm::deletePlaylist
            )
            Screen.Settings -> SettingsScreen(
                initialUrl = vm.serverUrl,
                initialSecret = vm.currentSecret(),
                initialDark = vm.darkTheme,
                initialPrefetch = vm.currentPrefetch(),
                initialViewer = vm.currentViewer(),
                onClearDownloads = vm::clearDownloads,
                onSave = vm::saveSettings,
                onBack = vm::goHome
            )
            is Screen.Editor -> PlaylistEditorScreen(
                initial = vm.playlistById(target.playlistId),
                loadScopes = {
                    val client = vm.newClient() ?: throw IllegalStateException("Set up your server in Settings first.")
                    client.scopes()
                },
                onSave = vm::savePlaylist,
                onCancel = vm::goHome
            )
            Screen.Slideshow -> vm.slideshow?.let { SlideshowScreen(session = it, onExit = vm::exitSlideshow) }
        }
    }
}
