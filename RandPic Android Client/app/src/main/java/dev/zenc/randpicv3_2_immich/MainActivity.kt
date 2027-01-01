package dev.zenc.randpicv3_2_immich

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import dev.zenc.randpicv3_2_immich.data.Playlist
import dev.zenc.randpicv3_2_immich.data.SecureStorage
import dev.zenc.randpicv3_2_immich.ui.screens.*
import dev.zenc.randpicv3_2_immich.ui.theme.RandPicTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val context = LocalContext.current
            var darkTheme by remember { mutableStateOf(SecureStorage.isDarkTheme(context)) }

            RandPicTheme(darkTheme = darkTheme) {
                Surface(
                    modifier = Modifier.fillMaxSize(),
                    color = MaterialTheme.colorScheme.background
                ) {
                    MainAppNavigator(onThemeChanged = { darkTheme = it })
                }
            }
        }
    }
}

@Composable
fun MainAppNavigator(onThemeChanged: (Boolean) -> Unit) {
    val context = LocalContext.current
    var currentScreen by remember { mutableStateOf("splash") }

    var baseUrl by remember { mutableStateOf("") }
    var apiKey by remember { mutableStateOf("") }
    var networkRoot by remember { mutableStateOf("") }
    var networkUser by remember { mutableStateOf("") }
    var networkPass by remember { mutableStateOf("") }

    var playlists by remember { mutableStateOf<List<Playlist>>(emptyList()) }
    var selectedPlaylist by remember { mutableStateOf<Playlist?>(null) }
    var editingPlaylist by remember { mutableStateOf<Playlist?>(null) }
    var selectedAssetIds by remember { mutableStateOf<List<String>>(emptyList()) }

    LaunchedEffect(Unit) {
        baseUrl = SecureStorage.getUrl(context)
        apiKey = SecureStorage.getApiKey(context)
        networkRoot = SecureStorage.getNetworkRoot(context)
        networkUser = SecureStorage.getNetworkUser(context)
        networkPass = SecureStorage.getNetworkPass(context)

        // Load saved playlists from storage on startup
        playlists = SecureStorage.getPlaylists(context)

        val savedPass = SecureStorage.getAppPassword(context)

        currentScreen = if (savedPass.isNotBlank()) {
            "login"
        } else {
            "setPassword"
        }
    }

    when (currentScreen) {
        "splash" -> {
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = MaterialTheme.colorScheme.primary)
            }
        }
        "login" -> LoginScreen(
            onUnlock = { currentScreen = "home" },
            onReset = {
                SecureStorage.clearAll(context)
                baseUrl = ""
                apiKey = ""
                networkRoot = ""
                networkUser = ""
                networkPass = ""
                playlists = emptyList()
                currentScreen = "setPassword"
            }
        )
        "setPassword" -> SetPasswordScreen(
            onPasswordSet = { pass ->
                SecureStorage.saveAppPassword(context, pass)
                currentScreen = "home"
            }
        )
        "home" -> HomeScreen(
            playlists = playlists,
            hasImmichConfigured = baseUrl.isNotBlank() && apiKey.isNotBlank(),
            onOpenSettings = { currentScreen = "settings" },
            onCreatePlaylist = {
                editingPlaylist = null
                currentScreen = "createPlaylist"
            },
            onEditPlaylist = { playlist ->
                editingPlaylist = playlist
                currentScreen = "createPlaylist"
            },
            onPlayPlaylist = { playlist ->
                selectedPlaylist = playlist
                currentScreen = "loading"
            },
            onDeletePlaylist = { playlist ->
                playlists = playlists.filter { it.id != playlist.id }
                // Persist updated list after deletion
                SecureStorage.savePlaylists(context, playlists)
            },
            onResetConfig = {
                SecureStorage.clearAll(context)
                playlists = emptyList()
                currentScreen = "setPassword"
            }
        )
        "settings" -> SettingsScreen(
            initialUrl = baseUrl,
            initialApiKey = apiKey,
            initialNetworkRoot = networkRoot,
            initialNetworkUser = networkUser,
            initialNetworkPass = networkPass,
            initialDarkTheme = SecureStorage.isDarkTheme(context),
            initialPreloadBuffer = SecureStorage.getPreloadBufferSize(context),
            onSaveSettings = { url, key, netRoot, netUser, netPass, isDark, preloadBuffer ->
                baseUrl = url
                apiKey = key
                networkRoot = netRoot
                networkUser = netUser
                networkPass = netPass

                SecureStorage.saveCredentials(context, url, key)
                SecureStorage.saveNetworkConfig(context, netRoot, netUser, netPass)
                SecureStorage.saveDarkTheme(context, isDark)
                SecureStorage.setPreloadBufferSize(context, preloadBuffer)

                onThemeChanged(isDark)
                currentScreen = "home"
            },
            onBack = { currentScreen = "home" }
        )
        "createPlaylist" -> PlaylistCreationScreen(
            baseUrl = baseUrl,
            apiKey = apiKey,
            networkRoot = networkRoot,
            initialPlaylist = editingPlaylist,
            onSavePlaylist = { savedPlaylist ->
                val existingIndex = playlists.indexOfFirst { it.id == savedPlaylist.id }
                playlists = if (existingIndex != -1) {
                    playlists.toMutableList().apply { set(existingIndex, savedPlaylist) }
                } else {
                    playlists + savedPlaylist
                }

                // Persist updated list after create/edit
                SecureStorage.savePlaylists(context, playlists)

                editingPlaylist = null
                currentScreen = "home"
            },
            onCancel = {
                editingPlaylist = null
                currentScreen = "home"
            }
        )
        "loading" -> {
            val playlist = selectedPlaylist
            if (playlist != null) {
                LoadingSlideshowScreen(
                    baseUrl = baseUrl,
                    apiKey = apiKey,
                    playlist = playlist,
                    onLoaded = { assetIds ->
                        selectedAssetIds = assetIds
                        currentScreen = "slideshow"
                    },
                    onError = { currentScreen = "home" }
                )
            } else {
                LaunchedEffect(Unit) { currentScreen = "home" }
            }
        }
        "slideshow" -> SlideshowScreen(
            baseUrl = baseUrl,
            apiKey = apiKey,
            rawAssetIds = selectedAssetIds,
            onBack = { currentScreen = "home" }
        )
    }
}