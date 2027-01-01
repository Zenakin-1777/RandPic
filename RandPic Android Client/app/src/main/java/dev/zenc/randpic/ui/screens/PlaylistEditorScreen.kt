package dev.zenc.randpic.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import dev.zenc.randpic.data.FolderLine
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.Playlist
import dev.zenc.randpic.data.PlaylistSource
import dev.zenc.randpic.data.PoolInfo
import dev.zenc.randpic.data.ScopeList
import dev.zenc.randpic.data.Selection
import dev.zenc.randpic.data.folderText
import dev.zenc.randpic.data.parentsOf
import dev.zenc.randpic.network.ImgServeClient
import kotlin.math.min
import kotlin.math.roundToInt
import kotlinx.coroutines.CancellationException
import java.text.NumberFormat
import java.util.UUID

private sealed interface Loaded {
    data object Loading : Loaded
    data class Ready(val list: ScopeList) : Loaded
    data class Failed(val message: String) : Loaded
}

@Composable
fun PlaylistEditorScreen(
    initial: Playlist?,
    loadScopes: suspend () -> ScopeList,
    onSave: (Playlist) -> Unit,
    onCancel: () -> Unit
) {
    var name by rememberSaveable { mutableStateOf(initial?.name ?: "") }
    var selection by remember { mutableStateOf(Selection(initial?.sources.orEmpty())) }
    // The folders around what is already chosen are open from the start.
    var open by remember { mutableStateOf(initial?.sources.orEmpty().flatMap { parentsOf(it.scope) }.toSet()) }
    var query by rememberSaveable { mutableStateOf("") }
    var reload by remember { mutableIntStateOf(0) }
    var loaded by remember { mutableStateOf<Loaded>(Loaded.Loading) }

    LaunchedEffect(reload) {
        loaded = Loaded.Loading
        loaded = try {
            Loaded.Ready(loadScopes())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Loaded.Failed(ImgServeClient.friendlyMessage(e))
        }
    }

    val maxSources = (loaded as? Loaded.Ready)?.list?.maxSources ?: Int.MAX_VALUE
    val sources = selection.sources
    val tooMany = sources.size > maxSources
    val canSave = name.isNotBlank() && sources.isNotEmpty() && !tooMany

    Column(modifier = Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onCancel) { Icon(Icons.Default.Close, contentDescription = "Cancel") }
            Text(
                if (initial == null) "New playlist" else "Edit playlist",
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f)
            )
            TextButton(
                enabled = canSave,
                onClick = {
                    onSave(
                        Playlist(
                            id = initial?.id ?: UUID.randomUUID().toString(),
                            name = name.trim(),
                            sources = sources
                        )
                    )
                }
            ) { Text("Save") }
        }

        OutlinedTextField(
            value = name,
            onValueChange = { name = it },
            label = { Text("Playlist name") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp)
        )
        Spacer(Modifier.height(12.dp))
        Text(
            if (tooMany) "A playlist can hold $maxSources selections. Remove ${sources.size - maxSources}."
            else "Choose what to show. A folder includes everything inside it.",
            style = MaterialTheme.typography.bodySmall,
            color = if (tooMany) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 20.dp)
        )
        Spacer(Modifier.height(8.dp))

        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (val state = loaded) {
                Loaded.Loading -> CircularProgressIndicator(Modifier.align(Alignment.Center))
                is Loaded.Failed -> Column(
                    Modifier.align(Alignment.Center).padding(32.dp),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    Text(state.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                    Spacer(Modifier.height(12.dp))
                    OutlinedButton(onClick = { reload++ }) { Text("Try again") }
                }
                is Loaded.Ready -> FolderChoice(
                    list = state.list,
                    selection = selection,
                    onSelect = { selection = it },
                    open = open,
                    onToggle = { folder -> open = if (folder in open) open - folder else open + folder },
                    query = query,
                    onQuery = { query = it },
                    onReload = { reload++ }
                )
            }
        }
    }
}

/** The server's folders: a tree to open level by level, or the results of a search through all of them. */
@Composable
private fun FolderChoice(
    list: ScopeList,
    selection: Selection,
    onSelect: (Selection) -> Unit,
    open: Set<String>,
    onToggle: (String) -> Unit,
    query: String,
    onQuery: (String) -> Unit,
    onReload: () -> Unit
) {
    val searching = query.isNotBlank()
    val lines = remember(list, open, query) {
        if (searching) list.folders.search(query).map { FolderLine(it, 0, hasFolders = false) } else list.folders.lines(open)
    }
    val missing = selection.sources.filter { (list.folders[it.scope]?.pool(it.media)?.count ?: 0L) == 0L }
    val advice = advice(list)

    LazyColumn(contentPadding = PaddingValues(start = 8.dp, end = 16.dp, top = 4.dp, bottom = 16.dp)) {
        if (advice != null) {
            item(key = "advice") {
                Column(Modifier.padding(start = 12.dp, bottom = 8.dp)) {
                    Text(advice, style = MaterialTheme.typography.bodyMedium)
                    TextButton(onClick = onReload) { Text("Check again") }
                }
            }
        }
        items(missing, key = { "missing:${it.media}:${it.scope}" }) { source ->
            MissingSource(source, onRemove = { onSelect(selection.without(source.scope, source.media)) })
        }
        if (list.folders.size > 8) {
            item(key = "search") {
                OutlinedTextField(
                    value = query,
                    onValueChange = onQuery,
                    placeholder = { Text("Find a folder") },
                    leadingIcon = { Icon(Icons.Default.Search, contentDescription = null) },
                    trailingIcon = if (!searching) null else {
                        { IconButton(onClick = { onQuery("") }) { Icon(Icons.Default.Close, contentDescription = "Clear the search") } }
                    },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth().padding(start = 12.dp, bottom = 8.dp)
                )
            }
        }
        items(lines, key = { "folder:${it.scope.name}" }) { line ->
            FolderItem(
                line = line,
                name = if (searching) folderText(line.scope.name) else line.scope.title,
                isOpen = line.scope.name in open,
                onToggle = { onToggle(line.scope.name) },
                pageSize = list.pageSize,
                selection = selection,
                onSelect = onSelect
            )
        }
        if (searching && lines.isEmpty()) {
            item(key = "nothing") {
                Text(
                    "No folder has that in its name.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(start = 12.dp, top = 8.dp)
                )
            }
        }
    }
}

/** What to know about the list, above all why there may be no videos in it. Null if all is well. */
private fun advice(list: ScopeList): String? = when {
    list.scopes.isEmpty() && list.scanning -> "The server is still scanning its folders. Try again in a moment."
    list.scopes.isEmpty() -> "The server has no folders with images or videos yet."
    !list.supportsVideos -> "Only images can be chosen. Videos need imgserve 1.2 or newer on the server."
    list.total(Media.VIDEO) > 0L -> null
    list.scanning -> "The server is still looking for videos. Try again in a moment."
    else -> "The server found no videos in these folders. If you added some since its last scan, rescan it in the settings."
}

@Composable
private fun MissingSource(source: PlaylistSource, onRemove: () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer),
        modifier = Modifier.padding(start = 12.dp, bottom = 8.dp)
    ) {
        Row(
            Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 4.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(Modifier.weight(1f)) {
                Text(folderText(source.scope), style = MaterialTheme.typography.titleSmall)
                val gone = if (source.media == Media.VIDEO) "Its videos are" else "Its images are"
                Text("$gone no longer on the server", style = MaterialTheme.typography.bodySmall)
            }
            TextButton(onClick = onRemove) { Text("Remove") }
        }
    }
}

/** One folder, with a chip for its images and one for its videos. A kind it doesn't have is left out. */
@Composable
private fun FolderItem(
    line: FolderLine,
    name: String,
    isOpen: Boolean,
    onToggle: () -> Unit,
    pageSize: Int,
    selection: Selection,
    onSelect: (Selection) -> Unit
) {
    val scope = line.scope
    val offered = Media.entries.filter { (scope.pool(it)?.count ?: 0L) > 0L }
    val cover = offered.firstNotNullOfOrNull { selection.coveredBy(scope.name, it) }
    val chosenInside = if (line.hasFolders && !isOpen) selection.countInside(scope.name) else 0
    val note = when {
        offered.isEmpty() -> "Empty"
        cover != null -> "Included in ${folderText(cover)}"
        chosenInside > 0 -> "$chosenInside chosen inside"
        else -> null
    }

    Column(Modifier.fillMaxWidth().padding(start = INDENT * line.depth.coerceAtMost(MAX_INDENTS))) {
        Row(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(8.dp))
                .clickable(
                    enabled = line.hasFolders,
                    onClickLabel = if (isOpen) "Hide the folders inside" else "Show the folders inside",
                    onClick = onToggle
                )
                .heightIn(min = 48.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(Modifier.width(NAME_START), contentAlignment = Alignment.Center) {
                if (line.hasFolders) {
                    Icon(
                        if (isOpen) Icons.Default.KeyboardArrowDown else Icons.AutoMirrored.Default.KeyboardArrowRight,
                        contentDescription = null
                    )
                }
            }
            Column(Modifier.weight(1f).padding(vertical = 4.dp)) {
                Text(name, style = MaterialTheme.typography.titleMedium)
                if (note != null) {
                    Text(note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        FlowRow(Modifier.padding(start = NAME_START), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (media in offered) {
                MediaChip(
                    text = countText(scope.pool(media)?.count ?: 0L, media),
                    chosen = selection.get(scope.name, media) != null,
                    covered = selection.coveredBy(scope.name, media) != null,
                    onChange = { on ->
                        onSelect(if (on) selection.with(PlaylistSource(scope.name, media)) else selection.without(scope.name, media))
                    }
                )
            }
        }
        for (media in offered) {
            val pool = scope.pool(media) ?: continue
            val source = selection.get(scope.name, media)
            val adjustable = source != null && pool.pages > 1 && selection.coveredBy(scope.name, media) == null
            AnimatedVisibility(visible = adjustable) {
                if (source != null) {
                    Column(Modifier.padding(start = NAME_START - 16.dp)) {
                        RangeControls(pool, media, pageSize, source, onChange = { onSelect(selection.with(it)) })
                    }
                }
            }
        }
        HorizontalDivider(Modifier.padding(start = NAME_START, top = 4.dp))
    }
}

@Composable
private fun MediaChip(text: String, chosen: Boolean, covered: Boolean, onChange: (Boolean) -> Unit) {
    val ticked = chosen || covered
    FilterChip(
        selected = ticked,
        enabled = !covered,
        onClick = { onChange(!chosen) },
        label = { Text(text) },
        leadingIcon = if (!ticked) null else {
            { Icon(Icons.Default.Check, contentDescription = null, modifier = Modifier.size(FilterChipDefaults.IconSize)) }
        }
    )
}

/** For example "1 video" or "1,200 images". */
private fun countText(count: Long, media: Media): String {
    val noun = if (media == Media.VIDEO) "video" else "image"
    return "${NumberFormat.getIntegerInstance().format(count)} $noun${if (count == 1L) "" else "s"}"
}

@Composable
private fun RangeControls(
    pool: PoolInfo,
    media: Media,
    pageSize: Int,
    source: PlaylistSource,
    onChange: (PlaylistSource) -> Unit
) {
    val fmt = remember { NumberFormat.getIntegerInstance() }
    val pages = pool.pages.toInt()
    val start = source.startPage.coerceIn(0, pages - 1)
    val maxCount = pages - start
    val untilEnd = source.pageCount == null
    val count = (source.pageCount ?: maxCount).coerceIn(1, maxCount)
    val from = start.toLong() * pageSize
    val to = min((start + count).toLong() * pageSize, pool.count)

    Column(Modifier.padding(horizontal = 16.dp)) {
        Text("${if (media == Media.VIDEO) "Videos" else "Images"} from page ${start + 1} of $pages", style = MaterialTheme.typography.bodyMedium)
        Slider(
            value = (start + 1).toFloat(),
            onValueChange = { v ->
                val s = v.roundToInt().coerceIn(1, pages) - 1
                onChange(source.copy(startPage = s, pageCount = source.pageCount?.coerceAtMost(pages - s)))
            },
            valueRange = 1f..pages.toFloat()
        )
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Continue to the end", style = MaterialTheme.typography.bodyMedium)
            Switch(checked = untilEnd, onCheckedChange = { on -> onChange(source.copy(startPage = start, pageCount = if (on) null else count)) })
        }
        if (!untilEnd && maxCount > 1) {
            Text("Pages to include: $count", style = MaterialTheme.typography.bodyMedium)
            Slider(
                value = count.toFloat(),
                onValueChange = { onChange(source.copy(startPage = start, pageCount = it.roundToInt().coerceIn(1, maxCount))) },
                valueRange = 1f..maxCount.toFloat()
            )
        }
        Text(
            "About ${fmt.format(to - from)} ${if (media == Media.VIDEO) "videos" else "images"} (${fmt.format(pageSize)} per page)",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 8.dp)
        )
    }
}

private val INDENT = 16.dp
private const val MAX_INDENTS = 6 // deeper folders would leave no room for their names
private val NAME_START = 40.dp
