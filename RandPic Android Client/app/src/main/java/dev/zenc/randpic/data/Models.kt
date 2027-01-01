package dev.zenc.randpic.data

import org.json.JSONArray
import org.json.JSONObject

// ---- Server API models (see imgserve docs/API.md) ---------------------------

/** The kinds of files the server holds. [api] is the name used on the wire and in saved playlists. */
enum class Media(val api: String) {
    IMAGE("image"),
    VIDEO("video");

    companion object {
        /** Servers and playlists from before videos were supported don't name the kind. */
        fun fromApi(name: String?): Media = entries.firstOrNull { it.api == name } ?: IMAGE
    }
}

/** All images, or all videos, of one folder. Each is counted and paged on its own. */
data class PoolInfo(val count: Long, val pages: Long)

/**
 * A folder on the server, including everything in its subfolders. [name] is its path.
 * [videos] is null if the server is older than imgserve 1.2 and doesn't know videos.
 */
data class ScopeInfo(val name: String, val images: PoolInfo, val videos: PoolInfo?) {
    val title: String get() = name.substringAfterLast('/')

    fun pool(media: Media): PoolInfo? = if (media == Media.IMAGE) images else videos
}

data class ScopeList(val pageSize: Int, val scanning: Boolean, val scopes: List<ScopeInfo>) {
    val supportsVideos: Boolean get() = scopes.any { it.videos != null }

    /** The server allows 16 folders, and since videos are supported, two sources for each. */
    val maxSources: Int get() = if (supportsVideos) 32 else 16

    val folders: FolderTree by lazy { FolderTree(scopes) }

    /** All images or videos on the server. Folders further down are already counted in those at the top. */
    fun total(media: Media): Long = folders.top.sumOf { it.pool(media)?.count ?: 0L }
}

data class CreatedSession(val id: String, val total: Long)

data class SessionInfo(val id: String, val total: Long, val cursor: Long, val stale: Boolean)

/**
 * One position in a shuffled session. [url] is relative to the server base URL.
 * [scope] is the top-level folder, [folder] is where exactly the file lies.
 */
data class SessionItem(val pos: Long, val scope: String, val folder: String, val media: Media, val id: Long, val url: String)

data class ItemsPage(val total: Long, val offset: Long, val items: List<SessionItem>)

// ---- App models -----------------------------------------------------------------

/**
 * Part of a playlist: pages [startPage, startPage + pageCount) of the images or videos of one server scope.
 * Pages are 0-based here (as on the server); the UI shows them 1-based.
 * [pageCount] == null means "everything from [startPage] to the end".
 */
data class PlaylistSource(
    val scope: String,
    val media: Media = Media.IMAGE,
    val startPage: Int = 0,
    val pageCount: Int? = null
) {
    val isWhole: Boolean get() = startPage == 0 && pageCount == null

    fun toJson(): JSONObject = JSONObject()
        .put("scope", scope)
        .put("media", media.api)
        .put("startPage", startPage)
        .put("pageCount", pageCount ?: JSONObject.NULL)

    companion object {
        fun fromJson(o: JSONObject) = PlaylistSource(
            scope = o.getString("scope"),
            media = Media.fromApi(o.optString("media")),
            startPage = o.optInt("startPage", 0),
            pageCount = if (o.isNull("pageCount")) null else o.getInt("pageCount")
        )
    }
}

/**
 * A saved viewing preset. [sessionId] remembers the last server session so the
 * slideshow can resume where it stopped; it is cleared when the playlist is edited.
 */
data class Playlist(
    val id: String,
    val name: String,
    val sources: List<PlaylistSource>,
    val sessionId: String? = null
) {
    fun toJson(): JSONObject {
        val arr = JSONArray()
        sources.forEach { arr.put(it.toJson()) }
        return JSONObject()
            .put("id", id)
            .put("name", name)
            .put("sessionId", sessionId ?: JSONObject.NULL)
            .put("sources", arr)
    }

    companion object {
        fun fromJson(o: JSONObject): Playlist {
            val arr = o.getJSONArray("sources")
            return Playlist(
                id = o.getString("id"),
                name = o.getString("name"),
                sources = List(arr.length()) { PlaylistSource.fromJson(arr.getJSONObject(it)) },
                sessionId = if (o.isNull("sessionId")) null else o.getString("sessionId")
            )
        }
    }
}

/** A one-line summary, for example "Landscapes · Trips (videos, pages 2–4) · Pets (images and videos)". */
fun describeSources(sources: List<PlaylistSource>): String =
    sources.groupBy { it.scope }.flatMap { (scope, parts) ->
        if (parts.size > 1 && parts.all { it.isWhole }) listOf("${folderText(scope)} (images and videos)") else parts.map(::describeSource)
    }.joinToString(" · ")

private fun describeSource(source: PlaylistSource): String {
    val first = source.startPage + 1
    val count = source.pageCount
    val details = listOfNotNull(
        "videos".takeIf { source.media == Media.VIDEO },
        when {
            source.isWhole -> null
            count == null -> "from page $first"
            count == 1 -> "page $first"
            else -> "pages $first–${first + count - 1}"
        }
    )
    val name = folderText(source.scope)
    return if (details.isEmpty()) name else "$name (${details.joinToString(", ")})"
}
