package dev.zenc.randpic.data

import java.security.MessageDigest
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

/** PBKDF2-HMAC-SHA256 hashing for the app-lock password (available on API 26+). */
object PasswordHasher {
    const val DEFAULT_ITERATIONS = 150_000
    private const val ALGORITHM = "PBKDF2WithHmacSHA256"
    private const val KEY_BITS = 256

    fun hash(password: String, salt: ByteArray, iterations: Int = DEFAULT_ITERATIONS): ByteArray {
        val spec = PBEKeySpec(password.toCharArray(), salt, iterations, KEY_BITS)
        try {
            return SecretKeyFactory.getInstance(ALGORITHM).generateSecret(spec).encoded
        } finally {
            spec.clearPassword()
        }
    }

    fun verify(password: String, salt: ByteArray, iterations: Int, expected: ByteArray): Boolean =
        MessageDigest.isEqual(hash(password, salt, iterations), expected)
}
