package dev.zenc.randpic.data

import org.json.JSONArray
import org.json.JSONObject

// ---- Server API models (see imgserve docs/API.md) ---------------------------

/** A top-level folder on the server; all nested subfolders form one pool. */
data class ScopeInfo(val name: String, val count: Long, val pages: Long, val generation: Long)

data class ScopeList(val pageSize: Int, val scanning: Boolean, val scopes: List<ScopeInfo>)

data class CreatedSession(val id: String, val total: Long)

data class SessionInfo(val id: String, val total: Long, val cursor: Long, val stale: Boolean)

/** One position in a shuffled session. [url] is relative to the server base URL. */
data class SessionItem(val pos: Long, val scope: String, val id: Long, val url: String)

data class ItemsPage(val total: Long, val offset: Long, val items: List<SessionItem>)

// ---- App models -----------------------------------------------------------------

/**
 * Part of a playlist: pages [startPage, startPage + pageCount) of one server scope.
 * Pages are 0-based here (as on the server); the UI shows them 1-based.
 * [pageCount] == null means "everything from [startPage] to the end".
 */
data class PlaylistSource(val scope: String, val startPage: Int = 0, val pageCount: Int? = null) {
    fun toJson(): JSONObject = JSONObject()
        .put("scope", scope)
        .put("startPage", startPage)
        .put("pageCount", pageCount ?: JSONObject.NULL)

    companion object {
        fun fromJson(o: JSONObject) = PlaylistSource(
            scope = o.getString("scope"),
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
