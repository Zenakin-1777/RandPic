package dev.zenc.randpic.data

import android.content.Context
import android.util.Base64
import androidx.core.content.edit
import org.json.JSONArray
import org.json.JSONException
import java.security.SecureRandom
import kotlin.math.min

/**
 * All persisted app state. Non-secret values live in plain SharedPreferences;
 * the server secret is encrypted by [SecretVault]; the app password is stored
 * only as a salted PBKDF2 hash.
 */
class AppSettings(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)
    private var secretCache: String? = null

    var serverUrl: String
        get() = prefs.getString(K_URL, "") ?: ""
        set(v) = prefs.edit { putString(K_URL, v.trim().trimEnd('/')) }

    var darkTheme: Boolean
        get() = prefs.getBoolean(K_DARK, true)
        set(v) = prefs.edit { putBoolean(K_DARK, v) }

    /** How many upcoming images are downloaded in advance (0 disables). */
    var prefetchAhead: Int
        get() = prefs.getInt(K_PREFETCH, DEFAULT_PREFETCH).coerceIn(0, MAX_PREFETCH)
        set(v) = prefs.edit { putInt(K_PREFETCH, v.coerceIn(0, MAX_PREFETCH)) }

    /** Gestures and video playback in the viewer. */
    var viewer: ViewerPrefs
        get() = ViewerPrefs.fromJson(prefs.getString(K_VIEWER, null))
        set(v) = prefs.edit { putString(K_VIEWER, v.toJson()) }

    // ---- server secret -------------------------------------------------------

    fun getSecret(): String {
        secretCache?.let { return it }
        val token = prefs.getString(K_SECRET, null) ?: return ""
        val plain = SecretVault.decrypt(token) ?: ""
        secretCache = plain
        return plain
    }

    fun setSecret(secret: String) {
        val clean = secret.trim()
        secretCache = clean
        prefs.edit {
            if (clean.isEmpty()) remove(K_SECRET) else putString(K_SECRET, SecretVault.encrypt(clean))
        }
    }

    val isServerConfigured: Boolean get() = serverUrl.isNotBlank() && getSecret().isNotBlank()

    // ---- playlists -------------------------------------------------------------

    fun getPlaylists(): List<Playlist> = try {
        val arr = JSONArray(prefs.getString(K_PLAYLISTS, "[]"))
        List(arr.length()) { Playlist.fromJson(arr.getJSONObject(it)) }
    } catch (e: JSONException) {
        emptyList()
    }

    fun savePlaylists(list: List<Playlist>) {
        val arr = JSONArray()
        list.forEach { arr.put(it.toJson()) }
        prefs.edit { putString(K_PLAYLISTS, arr.toString()) }
    }

    // ---- app password ----------------------------------------------------------

    fun hasAppPassword(): Boolean = prefs.contains(K_PW_HASH)

    fun setAppPassword(password: String) {
        val salt = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val iterations = PasswordHasher.DEFAULT_ITERATIONS
        val hash = PasswordHasher.hash(password, salt, iterations)
        prefs.edit {
            putString(K_PW_SALT, b64(salt))
            putString(K_PW_HASH, b64(hash))
            putInt(K_PW_ITER, iterations)
            remove(K_FAILS)
            remove(K_LOCK_UNTIL)
        }
    }

    fun verifyAppPassword(password: String): Boolean {
        val salt = prefs.getString(K_PW_SALT, null)?.let(::unb64) ?: return false
        val hash = prefs.getString(K_PW_HASH, null)?.let(::unb64) ?: return false
        return PasswordHasher.verify(password, salt, prefs.getInt(K_PW_ITER, PasswordHasher.DEFAULT_ITERATIONS), hash)
    }

    /** Milliseconds until another password attempt is allowed (0 = allowed now). */
    fun lockoutRemainingMs(now: Long = System.currentTimeMillis()): Long =
        (prefs.getLong(K_LOCK_UNTIL, 0L) - now).coerceAtLeast(0L)

    /** Free attempts, then exponential back-off: 5s, 10s, 20s ... capped at 5 minutes. */
    fun recordFailure(now: Long = System.currentTimeMillis()) {
        val fails = prefs.getInt(K_FAILS, 0) + 1
        prefs.edit {
            putInt(K_FAILS, fails)
            if (fails > FREE_ATTEMPTS) {
                val delay = min(5_000L shl (fails - FREE_ATTEMPTS - 1).coerceAtMost(10), MAX_LOCKOUT_MS)
                putLong(K_LOCK_UNTIL, now + delay)
            }
        }
    }

    fun clearFailures() = prefs.edit { remove(K_FAILS); remove(K_LOCK_UNTIL) }

    /** Wipes every setting, the encrypted secret and its Keystore key. */
    fun clearAll() {
        secretCache = null
        prefs.edit { clear() }
        SecretVault.deleteKey()
    }

    private fun b64(b: ByteArray) = Base64.encodeToString(b, Base64.NO_WRAP)
    private fun unb64(s: String): ByteArray = Base64.decode(s, Base64.NO_WRAP)

    companion object {
        const val DEFAULT_PREFETCH = 8
        const val MAX_PREFETCH = 30
        private const val FILE = "randpic_prefs"
        private const val K_URL = "server_url"
        private const val K_SECRET = "server_secret_enc"
        private const val K_DARK = "dark_theme"
        private const val K_PREFETCH = "prefetch_ahead"
        private const val K_VIEWER = "viewer"
        private const val K_PLAYLISTS = "playlists_v2"
        private const val K_PW_SALT = "pw_salt"
        private const val K_PW_HASH = "pw_hash"
        private const val K_PW_ITER = "pw_iter"
        private const val K_FAILS = "pw_fails"
        private const val K_LOCK_UNTIL = "pw_lock_until"
        private const val FREE_ATTEMPTS = 3
        private const val MAX_LOCKOUT_MS = 5 * 60_000L
    }
}
