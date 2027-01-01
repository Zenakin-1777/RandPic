package dev.zenc.randpic.network

import dev.zenc.randpic.data.ItemsPage
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.PlaylistSource
import dev.zenc.randpic.data.PoolInfo
import dev.zenc.randpic.data.ScopeInfo
import dev.zenc.randpic.data.ScopeList
import dev.zenc.randpic.data.SessionItem
import org.json.JSONArray
import org.json.JSONObject

// Between the server's JSON (docs/API.md) and the app's models. Free of networking, so it can be tested.

internal fun sessionRequest(sources: List<PlaylistSource>): JSONObject {
    val list = JSONArray()
    for (source in sources) {
        val o = JSONObject().put("scope", source.scope).put("start_page", source.startPage)
        if (source.pageCount != null) o.put("page_count", source.pageCount)
        // Only named when needed: servers before 1.2 reject fields they don't know.
        if (source.media != Media.IMAGE) o.put("media", source.media.api)
        list.put(o)
    }
    return JSONObject().put("sources", list)
}

internal fun parseScopes(o: JSONObject): ScopeList = ScopeList(
    pageSize = o.getInt("page_size"),
    scanning = o.optBoolean("scanning", false),
    scopes = o.getJSONArray("scopes").objects { s ->
        ScopeInfo(s.getString("name"), images = parsePool(s), videos = s.optJSONObject("videos")?.let(::parsePool))
    }
)

private fun parsePool(o: JSONObject) = PoolInfo(count = o.getLong("count"), pages = o.getLong("pages"))

internal fun parseItems(o: JSONObject): ItemsPage = ItemsPage(
    total = o.getLong("total"),
    offset = o.getLong("offset"),
    items = o.getJSONArray("items").objects { i ->
        SessionItem(
            pos = i.getLong("pos"),
            scope = i.getString("scope"),
            folder = i.optString("folder").ifEmpty { i.getString("scope") }, // absent before imgserve 1.3
            media = Media.fromApi(i.optString("media")),
            id = i.getLong("id"),
            url = i.getString("url")
        )
    }
)

private fun <T> JSONArray.objects(convert: (JSONObject) -> T): List<T> = List(length()) { convert(getJSONObject(it)) }
