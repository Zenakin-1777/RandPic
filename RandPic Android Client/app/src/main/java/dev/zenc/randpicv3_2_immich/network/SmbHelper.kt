package dev.zenc.randpicv3_2_immich.network

import android.util.Log
import com.hierynomus.msdtyp.AccessMask
import com.hierynomus.msfscc.FileAttributes
import com.hierynomus.mssmb2.SMB2CreateDisposition
import com.hierynomus.mssmb2.SMB2ShareAccess
import com.hierynomus.protocol.commons.EnumWithValue
import com.hierynomus.smbj.SMBClient
import com.hierynomus.smbj.auth.AuthenticationContext
import com.hierynomus.smbj.connection.Connection
import com.hierynomus.smbj.session.Session
import com.hierynomus.smbj.share.DiskShare
import java.net.URLDecoder
import java.nio.charset.StandardCharsets
import java.util.EnumSet
import java.util.concurrent.ConcurrentHashMap

object SmbHelper {
    private val memoryCache = ConcurrentHashMap<String, ByteArray>()

    data class SmbParsedUrl(val host: String, val shareName: String, val subPath: String)

    fun clearCache() {
        memoryCache.clear()
    }

    fun parseSmbUrl(inputUrl: String): SmbParsedUrl? {
        try {
            val cleaned = if (!inputUrl.startsWith("smb://")) "smb://$inputUrl" else inputUrl
            val withoutScheme = cleaned.removePrefix("smb://")
            val firstSlash = withoutScheme.indexOf('/')
            if (firstSlash == -1) return null

            val host = withoutScheme.substring(0, firstSlash)
            val remainder = withoutScheme.substring(firstSlash + 1)
            val secondSlash = remainder.indexOf('/')

            val shareName: String
            val rawSubPath: String

            if (secondSlash == -1) {
                shareName = remainder
                rawSubPath = ""
            } else {
                shareName = remainder.substring(0, secondSlash)
                rawSubPath = remainder.substring(secondSlash + 1)
            }

            val decodedSubPath = URLDecoder.decode(rawSubPath, StandardCharsets.UTF_8.name())
            val subPath = decodedSubPath.replace('/', '\\').trim('\\')

            return SmbParsedUrl(host, shareName, subPath)
        } catch (e: Exception) {
            Log.e("SmbHelper", "Failed to parse SMB URL: $inputUrl", e)
            return null
        }
    }

    fun testSmbConnection(rawUrl: String, user: String, pass: String): Result<Int> {
        return try {
            val parsed = parseSmbUrl(rawUrl) ?: return Result.failure(IllegalArgumentException("Invalid SMB URL format"))
            val client = SMBClient()
            client.use {
                val connection: Connection = it.connect(parsed.host)
                val ac = AuthenticationContext(user, pass.toCharArray(), "")
                val session: Session = connection.authenticate(ac)
                val share = session.connectShare(parsed.shareName) as DiskShare
                share.use { diskShare ->
                    val queryPath = parsed.subPath.ifEmpty { "" }
                    val list = diskShare.list(queryPath)
                    val count = list.count()
                    Result.success(count)
                }
            }
        } catch (e: Exception) {
            Log.e("SmbHelper", "SMB connection test failed", e)
            Result.failure(e)
        }
    }

    fun listSmbImagesRecursive(rawUrl: String, user: String, pass: String, relativeFolder: String): List<String> {
        val imagePaths = mutableListOf<String>()
        try {
            val parsed = parseSmbUrl(rawUrl) ?: return emptyList()
            val client = SMBClient()
            client.use {
                val connection: Connection = it.connect(parsed.host)
                val ac = AuthenticationContext(user, pass.toCharArray(), "")
                val session: Session = connection.authenticate(ac)
                val share = session.connectShare(parsed.shareName) as DiskShare
                share.use { diskShare ->
                    val cleanSub = parsed.subPath.trim('\\')
                    val cleanRelative = relativeFolder.replace("/", "\\").trim('\\')

                    // Smart path combination logic to prevent duplication
                    val startingPath = when {
                        cleanSub.isNotEmpty() && cleanRelative.isNotEmpty() -> {
                            // Normalize parts into segments to check for overlapping repetition
                            val subSegments = cleanSub.split("\\").filter { it.isNotBlank() }
                            val relSegments = cleanRelative.split("\\").filter { it.isNotBlank() }

                            // If relativeFolder already starts with the root subpath segments, use relativeFolder directly
                            val isAlreadyContained = relSegments.take(subSegments.size).joinToString("\\")
                                .equals(subSegments.joinToString("\\"), ignoreCase = true)

                            if (isAlreadyContained) {
                                cleanRelative
                            } else {
                                "$cleanSub\\$cleanRelative"
                            }
                        }
                        cleanRelative.isNotEmpty() -> cleanRelative
                        else -> cleanSub
                    }.trim('\\')

                    Log.d("SmbHelper", "Scanning SMB startingPath: '$startingPath' (RootSub: '$cleanSub', Relative: '$cleanRelative')")

                    fun traverse(currentPath: String) {
                        try {
                            val entries = diskShare.list(currentPath)
                            for (entry in entries) {
                                val name = entry.fileName
                                if (name == "." || name == "..") continue

                                val fullEntryPath = if (currentPath.isEmpty()) name else "$currentPath\\$name"
                                val isFolder = EnumWithValue.EnumUtils.isSet(entry.fileAttributes, FileAttributes.FILE_ATTRIBUTE_DIRECTORY)

                                if (isFolder) {
                                    traverse(fullEntryPath)
                                } else {
                                    val lower = name.lowercase()
                                    if (lower.endsWith(".jpg") || lower.endsWith(".jpeg") || lower.endsWith(".png") || lower.endsWith(".webp")) {
                                        val unifiedPath = fullEntryPath.replace("\\", "/")
                                        imagePaths.add("smb://${parsed.host}/${parsed.shareName}/$unifiedPath")
                                    }
                                }
                            }
                        } catch (e: Exception) {
                            Log.e("SmbHelper", "Error traversing SMB path '$currentPath': ${e.message}")
                        }
                    }

                    traverse(startingPath)
                }
            }
        } catch (e: Exception) {
            Log.e("SmbHelper", "Critical error during SMB scan initialization", e)
        }
        return imagePaths
    }

    fun fetchSmbImageBytes(rawSmbUrl: String, user: String, pass: String): ByteArray? {
        memoryCache[rawSmbUrl]?.let { return it }

        try {
            val parsed = parseSmbUrl(rawSmbUrl) ?: return null
            val client = SMBClient()
            client.use {
                val connection: Connection = it.connect(parsed.host)
                val ac = AuthenticationContext(user, pass.toCharArray(), "")
                val session: Session = connection.authenticate(ac)
                val sessionShare = session.connectShare(parsed.shareName)
                if (sessionShare !is DiskShare) return null

                sessionShare.use { diskShare ->
                    val filePath = parsed.subPath
                    if (diskShare.fileExists(filePath)) {
                        val file = diskShare.openFile(
                            filePath,
                            EnumSet.of(AccessMask.GENERIC_READ),
                            null,
                            SMB2ShareAccess.ALL,
                            SMB2CreateDisposition.FILE_OPEN,
                            null
                        )
                        file.use { f ->
                            val bytes = f.inputStream.readBytes()
                            memoryCache[rawSmbUrl] = bytes
                            return bytes
                        }
                    } else {
                        Log.e("SmbHelper", "SMB file does not exist at path: $filePath")
                    }
                }
            }
        } catch (e: Exception) {
            Log.e("SmbHelper", "Failed to fetch SMB image bytes for $rawSmbUrl", e)
        }
        return null
    }
}