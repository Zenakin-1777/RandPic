package dev.zenc.randpic.data

// Finding one's way through the server's folders, and choosing from them. No UI, so it can be tested.

/** How a folder is shown: "Trips/2025" becomes "Trips / 2025". */
fun folderText(path: String): String = path.replace("/", " / ")

private fun parentOf(path: String): String? = path.substringBeforeLast('/', "").ifEmpty { null }

/** The folders that [path] lies in, nearest first. */
fun parentsOf(path: String): Sequence<String> = generateSequence(parentOf(path), ::parentOf)

/** Sorts folders by name, each one directly before what is inside it. */
private val treeOrder = Comparator<List<String>> { a, b ->
    val different = a.zip(b).firstOrNull { (x, y) -> x != y }
    if (different != null) different.first.compareTo(different.second) else a.size - b.size
}

private fun <T> Iterable<T>.sortedAsTree(path: (T) -> String): List<T> =
    map { path(it).lowercase().split('/') to it }.sortedWith(compareBy(treeOrder) { it.first }).map { it.second }

/** A line in the list of folders. */
data class FolderLine(val scope: ScopeInfo, val depth: Int, val hasFolders: Boolean)

/** The folders of the server as a tree. Servers before imgserve 1.3 only list the top level. */
class FolderTree(scopes: List<ScopeInfo>) {
    private val all = scopes.sortedAsTree { it.name }
    private val byName = all.associateBy { it.name }

    // A folder whose parent isn't listed shows up in the nearest one that is.
    private val inside: Map<String?, List<ScopeInfo>> =
        all.groupBy { scope -> parentsOf(scope.name).firstOrNull { it in byName } }

    val top: List<ScopeInfo> get() = inside[null].orEmpty()
    val size: Int get() = all.size

    operator fun get(name: String): ScopeInfo? = byName[name]

    /** All folders whose parents are all in [open], in the order they are shown. */
    fun lines(open: Set<String>): List<FolderLine> = buildList {
        fun add(scopes: List<ScopeInfo>, depth: Int) {
            for (scope in scopes) {
                val folders = inside[scope.name].orEmpty()
                add(FolderLine(scope, depth, folders.isNotEmpty()))
                if (scope.name in open) add(folders, depth + 1)
            }
        }
        add(top, 0)
    }

    /** Folders at any depth whose name contains [query], or whose path does if it has a slash. */
    fun search(query: String): List<ScopeInfo> {
        val wanted = query.trim().lowercase().replace(Regex("\\s*/\\s*"), "/")
        return all.filter { wanted in (if ('/' in wanted) it.name else it.title).lowercase() }
    }
}

/**
 * What is ticked in the playlist editor. A whole folder covers the same kind of media in all folders
 * inside it. What is covered stays remembered, so unticking the outer folder brings it back.
 */
class Selection private constructor(private val chosen: Map<Pair<String, Media>, PlaylistSource>) {
    constructor(sources: List<PlaylistSource>) : this(sources.associateBy { it.scope to it.media })

    fun get(scope: String, media: Media): PlaylistSource? = chosen[scope to media]

    fun with(source: PlaylistSource) = Selection(chosen + (source.scope to source.media to source))

    fun without(scope: String, media: Media) = Selection(chosen - (scope to media))

    /** The folder around [scope] that already includes all of it, if there is one. */
    fun coveredBy(scope: String, media: Media): String? = parentsOf(scope).firstOrNull { get(it, media)?.isWhole == true }

    /** What the playlist needs to name, in the order of the folder tree. */
    val sources: List<PlaylistSource> by lazy {
        chosen.values.filter { coveredBy(it.scope, it.media) == null }.sortedBy { it.media }.sortedAsTree { it.scope }
    }

    /** How many ticks folders inside [scope] have, not counting covered ones. */
    fun countInside(scope: String): Int = sources.count { it.scope.startsWith("$scope/") }
}
