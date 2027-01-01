package dev.zenc.randpic.network

import okhttp3.Interceptor
import okhttp3.Response
import java.security.SecureRandom
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Request signing for imgserve (see server docs/API.md §1).
 *
 * signature = hex(HMAC-SHA256(secret, METHOD "\n" REQUEST_URI "\n" TIMESTAMP "\n" NONCE))
 */
object Signing {
    const val HEADER_TIMESTAMP = "X-Img-Timestamp"
    const val HEADER_NONCE = "X-Img-Nonce"
    const val HEADER_SIGNATURE = "X-Img-Signature"

    fun sign(secret: ByteArray, method: String, target: String, timestamp: String, nonce: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(secret, "HmacSHA256"))
        return mac.doFinal("$method\n$target\n$timestamp\n$nonce".toByteArray(Charsets.UTF_8)).toHex()
    }
}

internal fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }

/**
 * Signs every outgoing request. Installed as a *network* interceptor so that
 * each network attempt (including connection retries) carries a fresh nonce;
 * the server rejects reused nonces.
 */
class SignatureInterceptor(private val secret: ByteArray) : Interceptor {
    private val random = SecureRandom()

    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        val timestamp = (System.currentTimeMillis() / 1000).toString()
        val nonce = ByteArray(16).also { random.nextBytes(it) }.toHex()
        val url = request.url
        val target = url.encodedPath + (url.encodedQuery?.let { "?$it" } ?: "")
        val signature = Signing.sign(secret, request.method, target, timestamp, nonce)
        return chain.proceed(
            request.newBuilder()
                .header(Signing.HEADER_TIMESTAMP, timestamp)
                .header(Signing.HEADER_NONCE, nonce)
                .header(Signing.HEADER_SIGNATURE, signature)
                .build()
        )
    }
}
