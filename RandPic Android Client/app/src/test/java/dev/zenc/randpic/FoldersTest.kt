package dev.zenc.randpic

import dev.zenc.randpic.data.FolderTree
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.PlaylistSource
import dev.zenc.randpic.data.PoolInfo
import dev.zenc.randpic.data.ScopeInfo
import dev.zenc.randpic.data.ScopeList
import dev.zenc.randpic.data.Selection
import dev.zenc.randpic.data.describeSources
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

private fun scopes(vararg names: String) = names.map { ScopeInfo(it, PoolInfo(10, 1), PoolInfo(2, 1)) }

class FolderTreeTest {
    private val tree = FolderTree(scopes("b", "a", "a/x", "a/x/1", "a/Y", "a b", "b/lost/deep"))

    @Test
    fun opensLevelByLevel() {
        assertEquals(listOf("a", "a b", "b"), tree.top.map { it.name })
        assertEquals(listOf("a", "a b", "b"), tree.lines(emptySet()).map { it.scope.name })
        val open = tree.lines(setOf("a", "a/x"))
        assertEquals(listOf("a" to 0, "x" to 1, "1" to 2, "Y" to 1, "a b" to 0, "b" to 0), open.map { it.scope.title to it.depth })
        assertEquals(listOf(true, true, false, false, false, true), open.map { it.hasFolders })
    }

    /** Its own parent isn't in the list. */
    @Test
    fun orphansAppearInTheNearestFolder() {
        assertEquals("b/lost/deep", tree.lines(setOf("b")).last().scope.name)
    }

    @Test
    fun searchesNamesAndPaths() {
        assertEquals(listOf("a/Y"), tree.search(" y ").map { it.name })
        assertEquals(listOf("a/x", "a/x/1"), tree.search("A / X").map { it.name })
    }

    @Test
    fun countsEachFileOnce() {
        assertEquals(30L, ScopeList(10, false, scopes("a", "a/x", "b", "c")).total(Media.IMAGE))
    }
}

class SelectionTest {
    private val inner = PlaylistSource("a/x/1")
    private val outer = PlaylistSource("a")
    private val videos = PlaylistSource("a/x", Media.VIDEO)
    private val selection = Selection(listOf(PlaylistSource("ab"), videos, inner))

    @Test
    fun aWholeFolderCoversWhatIsInside() {
        val both = selection.with(outer)
        assertEquals("a", both.coveredBy("a/x/1", Media.IMAGE))
        assertNull(both.coveredBy("a/x", Media.VIDEO))
        assertNull(both.coveredBy("ab", Media.IMAGE))
        assertEquals(listOf(outer, videos, PlaylistSource("ab")), both.sources)
        assertEquals(listOf(videos, inner, PlaylistSource("ab")), both.without("a", Media.IMAGE).sources)
        assertEquals(2, selection.countInside("a"))
    }

    @Test
    fun partOfAFolderCoversNothing() {
        assertEquals(4, selection.with(outer.copy(pageCount = 2)).sources.size)
    }

    @Test
    fun describesPaths() {
        assertEquals("a / x (videos) · a / x / 1 · ab", describeSources(selection.sources))
    }
}
