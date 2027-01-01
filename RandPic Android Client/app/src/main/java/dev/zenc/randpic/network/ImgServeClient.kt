package dev.zenc.randpic.network

import dev.zenc.randpic.data.CreatedSession
import dev.zenc.randpic.data.ItemsPage
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.PlaylistSource
import dev.zenc.randpic.data.ScopeList
import dev.zenc.randpic.data.SessionInfo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import okhttp3.Call
import okhttp3.Callback
import okhttp3.Dispatcher
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLException
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** An error response from the server (HTTP status plus the server's error code). */
class ApiException(val status: Int, val code: String?, message: String) : Exception(message)

/** Typed, signed client for the imgserve API. One instance per (url, secret) pair. */
class ImgServeClient(baseUrl: String, secret: String) {
    private val base = baseUrl.trim().trimEnd('/')

    /** Shared with the image loader and the video player, so everything is signed the same way. */
    val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .dispatcher(Dispatcher().apply {
            maxRequests = 32
            maxRequestsPerHost = 12 // prefetching must not starve the image being shown
        })
        .addNetworkInterceptor(SignatureInterceptor(secret.toByteArray(Charsets.UTF_8)))
        .build()

    fun absoluteUrl(path: String): String = base + path

    suspend fun health() {
        request("GET", "/v1/health")
    }

    suspend fun scopes(): ScopeList = parseScopes(request("GET", "/v1/scopes") ?: throw emptyBody())

    suspend fun createSession(sources: List<PlaylistSource>): CreatedSession {
        val o = try {
            request("POST", "/v1/sessions", sessionRequest(sources))
        } catch (e: ApiException) {
            // Servers before 1.2 refuse the whole request when it mentions videos.
            if (e.code == "bad_request" && sources.any { it.media == Media.VIDEO }) {
                throw ApiException(e.status, "videos_unsupported", "This playlist has videos, which need imgserve 1.2 on the server.")
            }
            throw e
        } ?: throw emptyBody()
        return CreatedSession(o.getString("session_id"), o.getLong("total"))
    }

    suspend fun getSession(id: String): SessionInfo {
        val o = request("GET", "/v1/sessions/$id") ?: throw emptyBody()
        return SessionInfo(o.getString("session_id"), o.getLong("total"), o.getLong("cursor"), o.getBoolean("stale"))
    }

    suspend fun items(id: String, offset: Long, limit: Int): ItemsPage =
        parseItems(request("GET", "/v1/sessions/$id/items?offset=$offset&limit=$limit") ?: throw emptyBody())

    suspend fun setCursor(id: String, cursor: Long) {
        request("PUT", "/v1/sessions/$id/cursor", JSONObject().put("cursor", cursor))
    }

    suspend fun deleteSession(id: String) {
        request("DELETE", "/v1/sessions/$id")
    }

    suspend fun rescan() {
        request("POST", "/v1/rescan")
    }

    // ---- plumbing ---------------------------------------------------------------

    private suspend fun request(method: String, path: String, body: JSONObject? = null): JSONObject? {
        val builder = Request.Builder().url(base + path)
        val payload = when {
            body != null -> body.toString().toRequestBody(JSON)
            method == "POST" || method == "PUT" -> "".toRequestBody(JSON)
            else -> null
        }
        val response = http.newCall(builder.method(method, payload).build()).await()
        return withContext(Dispatchers.IO) {
            response.use { r ->
                val text = r.body.string()
                if (!r.isSuccessful) throw parseError(r.code, text)
                if (text.isBlank()) null else JSONObject(text)
            }
        }
    }

    private fun parseError(status: Int, text: String): ApiException = try {
        val o = JSONObject(text)
        ApiException(status, o.optString("error"), o.optString("message", "HTTP $status"))
    } catch (e: JSONException) {
        ApiException(status, null, "HTTP $status")
    }

    private fun emptyBody() = ApiException(500, null, "Empty response from server")

    private suspend fun Call.await(): Response = suspendCancellableCoroutine { cont ->
        cont.invokeOnCancellation { cancel() }
        enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                if (cont.isActive) cont.resumeWithException(e)
            }

            override fun onResponse(call: Call, response: Response) {
                if (cont.isCancelled) response.close() else cont.resume(response)
            }
        })
    }

    companion object {
        private val JSON = "application/json; charset=utf-8".toMediaType()

        private const val DROPPED =
            "The server closed the connection. This usually means a wrong secret, or this phone's clock is " +
                "off by more than a minute."

        /** Server errors that the user can do something about, by error code. */
        private val ADVICE = mapOf(
            "scope_not_found" to "A folder in this playlist is no longer on the server. Edit the playlist to remove it.",
            "empty_scope" to "A folder in this playlist no longer has the chosen images or videos. Edit the playlist.",
            "page_out_of_range" to "A folder in this playlist has fewer pages than before. Edit the playlist to choose a new start page.",
            "scan_in_progress" to "The server is already scanning the library."
        )

        /** Turns any failure into a short message suitable for the UI. */
        fun friendlyMessage(e: Throwable): String = when (e) {
            is ApiException -> when (e.status) {
                502, 503, 504 -> DROPPED
                else -> ADVICE[e.code] ?: e.message ?: "Server error (${e.status})"
            }
            is UnknownHostException -> "Can't find that server. Check the address."
            is SSLException -> "Secure connection failed. Check the address and certificate."
            is SocketTimeoutException -> "The server took too long to respond."
            is ConnectException -> "Couldn't reach the server."
            is IOException -> DROPPED
            else -> e.message ?: "Something went wrong."
        }
    }
}
