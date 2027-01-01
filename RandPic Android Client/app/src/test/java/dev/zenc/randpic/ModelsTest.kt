package dev.zenc.randpic

import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.NavigateBy
import dev.zenc.randpic.data.Playlist
import dev.zenc.randpic.data.PlaylistSource
import dev.zenc.randpic.data.VideoEnd
import dev.zenc.randpic.data.ViewerPrefs
import dev.zenc.randpic.data.describeSources
import dev.zenc.randpic.network.parseItems
import dev.zenc.randpic.network.parseScopes
import dev.zenc.randpic.network.sessionRequest
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PlaylistTest {
    @Test
    fun survivesSaving() {
        val playlist = Playlist(
            "id", "Mix",
            listOf(PlaylistSource("A", startPage = 2), PlaylistSource("A", Media.VIDEO, startPage = 1, pageCount = 3)),
            sessionId = "ab"
        )
        assertEquals(playlist, Playlist.fromJson(JSONObject(playlist.toJson().toString())))
    }

    /** Exactly what version 5.0 of the app stored. */
    @Test
    fun playlistsFromBeforeVideosAreImages() {
        val saved = """{"id":"1","name":"Old","sessionId":null,"sources":[{"scope":"A","startPage":3,"pageCount":null}]}"""
        assertEquals(listOf(PlaylistSource("A", Media.IMAGE, 3, null)), Playlist.fromJson(JSONObject(saved)).sources)
    }

    @Test
    fun describesItsSources() {
        val a = PlaylistSource("Landscapes")
        val b = PlaylistSource("Landscapes", Media.VIDEO)
        assertEquals("Landscapes", describeSources(listOf(a)))
        assertEquals("Landscapes (videos)", describeSources(listOf(b)))
        assertEquals("Landscapes (images and videos)", describeSources(listOf(a, b)))
        assertEquals("Landscapes · Landscapes (videos, pages 2–4)", describeSources(listOf(a, b.copy(startPage = 1, pageCount = 3))))
        assertEquals("Landscapes (from page 5)", describeSources(listOf(a.copy(startPage = 4))))
        assertEquals("Pets (page 1) · Landscapes", describeSources(listOf(PlaylistSource("Pets", pageCount = 1), a)))
    }
}

class WireTest {
    @Test
    fun imagesAreRequestedInAWayOldServersAccept() {
        val request = sessionRequest(listOf(PlaylistSource("A", startPage = 4, pageCount = 2), PlaylistSource("B", Media.VIDEO)))
        val (image, video) = List(2) { request.getJSONArray("sources").getJSONObject(it) }
        assertEquals(setOf("scope", "start_page", "page_count"), image.keys().asSequence().toSet())
        assertEquals("video", video.getString("media"))
        assertFalse(video.has("page_count"))
    }

    @Test
    fun scopesOfANewServer() {
        val list = parseScopes(
            JSONObject(
                """{"page_size":1000,"scanning":true,"scopes":[{"name":"A","count":1500,"pages":2,"generation":7,
                   "videos":{"count":12,"pages":1,"generation":7}}]}"""
            )
        )
        assertTrue(list.supportsVideos)
        assertEquals(32, list.maxSources)
        assertEquals(12L, list.scopes.single().pool(Media.VIDEO)?.count)
        assertEquals(1500L, list.scopes.single().pool(Media.IMAGE)?.count)
    }

    @Test
    fun scopesOfAnOldServer() {
        val list = parseScopes(JSONObject("""{"page_size":1000,"scopes":[{"name":"A","count":1,"pages":1,"generation":7}]}"""))
        assertFalse(list.supportsVideos)
        assertEquals(16, list.maxSources)
        assertNull(list.scopes.single().pool(Media.VIDEO))
    }

    @Test
    fun itemsOfNewAndOldServers() {
        val page = parseItems(
            JSONObject(
                """{"total":2,"offset":0,"items":[{"pos":0,"scope":"A","folder":"A/x","media":"video","id":5,"url":"/v1/videos/A/7/5"},
                   {"pos":1,"scope":"A","id":6,"url":"/v1/images/A/7/6"}]}"""
            )
        )
        assertEquals(listOf(Media.VIDEO, Media.IMAGE), page.items.map { it.media })
        assertEquals("/v1/videos/A/7/5", page.items[0].url)
        assertEquals(listOf("A/x", "A"), page.items.map { it.folder })
    }
}

class ViewerPrefsTest {
    @Test
    fun survivesSaving() {
        val prefs = ViewerPrefs(navigateBy = NavigateBy.SWIPE, videoEnd = VideoEnd.NEXT, videoMuted = false, ignoreEdges = false)
        assertEquals(prefs, ViewerPrefs.fromJson(prefs.toJson()))
    }

    @Test
    fun fallsBackToDefaults() {
        assertEquals(ViewerPrefs(), ViewerPrefs.fromJson(null))
        assertEquals(ViewerPrefs(), ViewerPrefs.fromJson("not json"))
        assertEquals(ViewerPrefs(), ViewerPrefs.fromJson("""{"videoEnd":"EXPLODE","unknown":1}"""))
    }
}
