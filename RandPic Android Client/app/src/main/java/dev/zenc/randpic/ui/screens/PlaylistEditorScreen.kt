package dev.zenc.randpic.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.zenc.randpic.data.Playlist
import dev.zenc.randpic.data.PlaylistSource
import dev.zenc.randpic.data.ScopeInfo
import dev.zenc.randpic.data.ScopeList
import dev.zenc.randpic.network.ImgServeClient
import kotlinx.coroutines.CancellationException
import java.text.NumberFormat
import java.util.UUID
import kotlin.math.min
import kotlin.math.roundToInt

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
    val selection = remember {
        mutableStateMapOf<String, PlaylistSource>().apply { initial?.sources?.forEach { put(it.scope, it) } }
    }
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

    val canSave = name.isNotBlank() && selection.isNotEmpty()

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
                            sources = selection.values.toList().sortedBy { it.scope.lowercase() }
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
            "Choose folders. Everything inside a folder, including subfolders, is shuffled together.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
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
                is Loaded.Ready -> {
                    val known = state.list.scopes.map { it.name }.toSet()
                    val missing = selection.keys.filter { it !in known }.sorted()
                    LazyColumn(
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        items(state.list.scopes, key = { it.name }) { info ->
                            ScopeCard(
                                info = info,
                                pageSize = state.list.pageSize,
                                source = selection[info.name],
                                onToggle = { on ->
                                    if (on) selection[info.name] = PlaylistSource(info.name) else selection.remove(info.name)
                                },
                                onChange = { selection[info.name] = it }
                            )
                        }
                        items(missing, key = { "missing:$it" }) { scope ->
                            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                                    Column(Modifier.weight(1f)) {
                                        Text(scope, style = MaterialTheme.typography.titleSmall)
                                        Text("No longer on the server", style = MaterialTheme.typography.bodySmall)
                                    }
                                    TextButton(onClick = { selection.remove(scope) }) { Text("Remove") }
                                }
                            }
                        }
                        if (state.list.scopes.isEmpty()) {
                            item { Text("The server has no folders yet. Has the first scan finished?", color = MaterialTheme.colorScheme.onSurfaceVariant) }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ScopeCard(
    info: ScopeInfo,
    pageSize: Int,
    source: PlaylistSource?,
    onToggle: (Boolean) -> Unit,
    onChange: (PlaylistSource) -> Unit
) {
    val fmt = remember { NumberFormat.getIntegerInstance() }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh)) {
        Column(Modifier.padding(bottom = 4.dp)) {
            Row(
                Modifier.fillMaxWidth().clickable { onToggle(source == null) }.padding(end = 16.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Checkbox(checked = source != null, onCheckedChange = onToggle)
                Column(Modifier.weight(1f)) {
                    Text(info.name, style = MaterialTheme.typography.titleMedium)
                    Text("${fmt.format(info.count)} images", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            AnimatedVisibility(visible = source != null && info.pages > 1) {
                if (source != null) RangeControls(info, pageSize, source, onChange)
            }
        }
    }
}

@Composable
private fun RangeControls(info: ScopeInfo, pageSize: Int, source: PlaylistSource, onChange: (PlaylistSource) -> Unit) {
    val fmt = remember { NumberFormat.getIntegerInstance() }
    val pages = info.pages.toInt()
    val start = source.startPage.coerceIn(0, pages - 1)
    val maxCount = pages - start
    val untilEnd = source.pageCount == null
    val count = (source.pageCount ?: maxCount).coerceIn(1, maxCount)
    val from = start.toLong() * pageSize
    val to = min((start + count).toLong() * pageSize, info.count)

    Column(Modifier.padding(horizontal = 16.dp)) {
        Text("Start at page ${start + 1} of $pages", style = MaterialTheme.typography.bodyMedium)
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
            "About ${fmt.format(to - from)} images (${fmt.format(pageSize)} per page)",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 8.dp)
        )
    }
}
