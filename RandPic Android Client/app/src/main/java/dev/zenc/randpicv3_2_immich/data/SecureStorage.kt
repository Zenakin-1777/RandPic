package dev.zenc.randpicv3_2_immich.data

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

object SecureStorage {
    private const val PREFS_FILE = "randpic_secure_prefs"
    private const val KEY_URL = "server_url"
    private const val KEY_API_KEY = "api_key"
    private const val KEY_APP_PASS = "app_password"
    private const val KEY_NETWORK_ROOT = "network_root"
    private const val KEY_NETWORK_USER = "network_user"
    private const val KEY_NETWORK_PASS = "network_pass"
    private const val KEY_DARK_THEME = "dark_theme"
    private const val KEY_PRELOAD_BUFFER = "preload_buffer_size"
    private const val KEY_PLAYLISTS = "saved_playlists" // Added key for playlists

    private val gson = Gson()

    private fun getPrefs(context: Context) = try {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            context,
            PREFS_FILE,
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    } catch (e: Exception) {
        context.getSharedPreferences(PREFS_FILE, Context.MODE_PRIVATE)
    }

    fun saveCredentials(context: Context, url: String, apiKey: String) {
        getPrefs(context).edit().putString(KEY_URL, url).putString(KEY_API_KEY, apiKey).apply()
    }

    fun getUrl(context: Context): String = getPrefs(context).getString(KEY_URL, "") ?: ""
    fun getApiKey(context: Context): String = getPrefs(context).getString(KEY_API_KEY, "") ?: ""

    fun saveAppPassword(context: Context, password: String) {
        getPrefs(context).edit().putString(KEY_APP_PASS, password).apply()
    }

    fun getAppPassword(context: Context): String = getPrefs(context).getString(KEY_APP_PASS, "") ?: ""

    fun saveNetworkConfig(context: Context, root: String, user: String, pass: String) {
        getPrefs(context).edit()
            .putString(KEY_NETWORK_ROOT, root)
            .putString(KEY_NETWORK_USER, user)
            .putString(KEY_NETWORK_PASS, pass)
            .apply()
    }

    fun getNetworkRoot(context: Context): String = getPrefs(context).getString(KEY_NETWORK_ROOT, "") ?: ""
    fun getNetworkUser(context: Context): String = getPrefs(context).getString(KEY_NETWORK_USER, "") ?: ""
    fun getNetworkPass(context: Context): String = getPrefs(context).getString(KEY_NETWORK_PASS, "") ?: ""

    fun saveDarkTheme(context: Context, isDark: Boolean) {
        getPrefs(context).edit().putBoolean(KEY_DARK_THEME, isDark).apply()
    }

    fun isDarkTheme(context: Context): Boolean = getPrefs(context).getBoolean(KEY_DARK_THEME, true)

    fun getPreloadBufferSize(context: Context): Int {
        return getPrefs(context).getInt(KEY_PRELOAD_BUFFER, 10)
    }

    fun setPreloadBufferSize(context: Context, size: Int) {
        getPrefs(context).edit().putInt(KEY_PRELOAD_BUFFER, size.coerceIn(0, 100)).apply()
    }

    // --- Playlist Persistence Logic ---
    fun savePlaylists(context: Context, playlists: List<Playlist>) {
        val json = gson.toJson(playlists)
        getPrefs(context).edit().putString(KEY_PLAYLISTS, json).apply()
    }

    fun getPlaylists(context: Context): List<Playlist> {
        val json = getPrefs(context).getString(KEY_PLAYLISTS, null) ?: return emptyList()
        return try {
            val type = object : TypeToken<List<Playlist>>() {}.type
            gson.fromJson(json, type) ?: emptyList()
        } catch (e: Exception) {
            emptyList()
        }
    }
    // ----------------------------------

    fun clearAll(context: Context) {
        getPrefs(context).edit().clear().apply()
    }
}