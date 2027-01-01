package dev.zenc.randpic

import dev.zenc.randpic.data.PasswordHasher
import dev.zenc.randpic.network.Signing
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SigningTest {
    /** Same vector as TestKnownVector in the Go server (internal/auth/auth_test.go). */
    @Test
    fun matchesServerKnownVector() {
        val secret = "k".repeat(32).toByteArray(Charsets.UTF_8)
        val sig = Signing.sign(
            secret, "GET", "/v1/sessions/ab12/items?offset=0&limit=50", "1800000000", "aaaaaaaaaaaaaaaa"
        )
        assertEquals("b253fbd85344207433c88e97423be8ba8d7d69ac7bb96cc3e6c8c2c2f3ea35f5", sig)
    }

    @Test
    fun signatureDependsOnMethodAndTarget() {
        val secret = "k".repeat(32).toByteArray(Charsets.UTF_8)
        val base = Signing.sign(secret, "GET", "/v1/scopes", "1", "n".repeat(16))
        assertFalse(base == Signing.sign(secret, "POST", "/v1/scopes", "1", "n".repeat(16)))
        assertFalse(base == Signing.sign(secret, "GET", "/v1/health", "1", "n".repeat(16)))
    }
}

class PasswordHasherTest {
    private val salt = ByteArray(16) { it.toByte() }

    @Test
    fun hashIsDeterministicForSameInputs() {
        assertArrayEquals(PasswordHasher.hash("hunter2", salt, 1_000), PasswordHasher.hash("hunter2", salt, 1_000))
    }

    @Test
    fun verifyAcceptsRightAndRejectsWrongPassword() {
        val stored = PasswordHasher.hash("correct horse", salt, 1_000)
        assertTrue(PasswordHasher.verify("correct horse", salt, 1_000, stored))
        assertFalse(PasswordHasher.verify("wrong", salt, 1_000, stored))
    }

    @Test
    fun differentSaltsGiveDifferentHashes() {
        val other = ByteArray(16) { (it + 1).toByte() }
        assertFalse(PasswordHasher.hash("pw", salt, 1_000).contentEquals(PasswordHasher.hash("pw", other, 1_000)))
    }
}
