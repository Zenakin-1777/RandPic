package dev.zenc.randpic.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.AppSettings
import dev.zenc.randpic.data.NavigateBy
import dev.zenc.randpic.data.SwipeLength
import dev.zenc.randpic.data.VideoEnd
import dev.zenc.randpic.data.ViewerPrefs
import dev.zenc.randpic.network.ImgServeClient
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.text.NumberFormat
import kotlin.math.roundToInt

private sealed interface Probe {
    data object Idle : Probe
    data object Running : Probe
    data class Ok(val text: String) : Probe
    data class Failed(val text: String) : Probe
}

@Composable
fun SettingsScreen(
    initialUrl: String,
    initialSecret: String,
    initialDark: Boolean,
    initialPrefetch: Int,
    initialViewer: ViewerPrefs,
    onClearDownloads: (onDone: () -> Unit) -> Unit,
    onSave: (url: String, secret: String, dark: Boolean, prefetch: Int, viewer: ViewerPrefs) -> Unit,
    onBack: () -> Unit
) {
    var url by rememberSaveable { mutableStateOf(initialUrl) }
    var secret by remember { mutableStateOf(initialSecret) } // deliberately not saved to instance state
    var showSecret by remember { mutableStateOf(false) }
    var dark by rememberSaveable { mutableStateOf(initialDark) }
    var prefetch by remember { mutableFloatStateOf(initialPrefetch.toFloat()) }
    var viewer by remember { mutableStateOf(initialViewer) }
    var cleared by remember { mutableStateOf(false) }
    var probe by remember { mutableStateOf<Probe>(Probe.Idle) }
    var rescanNote by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    val cleanUrl = url.trim().trimEnd('/')
    val urlError = when {
        cleanUrl.isEmpty() -> null
        !cleanUrl.startsWith("https://") -> "Use an https:// address so the connection is encrypted"
        else -> null
    }
    val secretError = if (secret.isNotBlank() && secret.trim().length < 32) "The secret is at least 32 characters (use the output of imgserve genkey)" else null
    val canConnect = cleanUrl.isNotEmpty() && urlError == null && secret.isNotBlank() && secretError == null

    fun runProbe(rescan: Boolean) {
        probe = Probe.Running
        rescanNote = null
        scope.launch {
            try {
                val client = ImgServeClient(cleanUrl, secret.trim())
                if (rescan) {
                    client.rescan()
                    rescanNote = "Rescan started on the server. New images and videos appear when it finishes."
                }
                val list = client.scopes()
                val fmt = NumberFormat.getIntegerInstance()
                val images = fmt.format(list.total(Media.IMAGE))
                val videos = fmt.format(list.total(Media.VIDEO))
                val top = list.folders.top.size
                val nested = list.folders.size - top
                probe = Probe.Ok(
                    "Connected. ${fmt.format(top)} folder${if (top == 1) "" else "s"}" +
                        (if (nested > 0) " with ${fmt.format(nested)} subfolder${if (nested == 1) "" else "s"}" else "") +
                        ", $images images, " +
                        (if (list.supportsVideos) "$videos videos." else "no videos: the server needs imgserve 1.2 for them.") +
                        if (list.scanning) " The library is being scanned." else ""
                )
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                probe = Probe.Failed(ImgServeClient.friendlyMessage(e))
            }
        }
    }

    Column(modifier = Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") }
            Text("Settings", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
            TextButton(
                onClick = { onSave(cleanUrl, secret.trim(), dark, prefetch.roundToInt(), viewer) },
                enabled = urlError == null && secretError == null
            ) { Text("Save") }
        }

        Column(
            modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            SectionLabel("Server")
            OutlinedTextField(
                value = url,
                onValueChange = { url = it; probe = Probe.Idle },
                label = { Text("Server address") },
                placeholder = { Text("https://images.example.com") },
                singleLine = true,
                isError = urlError != null,
                supportingText = { urlError?.let { Text(it) } },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
                value = secret,
                onValueChange = { secret = it; probe = Probe.Idle },
                label = { Text("Shared secret") },
                singleLine = true,
                isError = secretError != null,
                supportingText = { secretError?.let { Text(it) } },
                visualTransformation = if (showSecret) VisualTransformation.None else PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                trailingIcon = { TextButton(onClick = { showSecret = !showSecret }) { Text(if (showSecret) "Hide" else "Show") } },
                modifier = Modifier.fillMaxWidth()
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Button(onClick = { runProbe(rescan = false) }, enabled = canConnect && probe != Probe.Running) {
                    if (probe == Probe.Running) {
                        CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
                        Spacer(Modifier.width(8.dp))
                    }
                    Text("Test connection")
                }
                Spacer(Modifier.width(8.dp))
                OutlinedButton(onClick = { runProbe(rescan = true) }, enabled = canConnect && probe != Probe.Running) {
                    Text("Rescan library")
                }
            }
            when (val p = probe) {
                is Probe.Ok -> Text(p.text, color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodyMedium)
                is Probe.Failed -> Text(p.text, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                else -> Unit
            }
            rescanNote?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }

            HorizontalDivider(Modifier.padding(vertical = 4.dp))
            SectionLabel("Gestures")
            Choice(
                title = "Go to the next or previous item by",
                options = listOf(
                    NavigateBy.TAP_AND_SWIPE to "Tap or swipe",
                    NavigateBy.SWIPE to "Swipe",
                    NavigateBy.TAP to "Tap"
                ),
                selected = viewer.navigateBy,
                onSelect = { viewer = viewer.copy(navigateBy = it) }
            )
            if (viewer.navigateBy.swipes) {
                Choice(
                    title = "Swipe length",
                    options = listOf(SwipeLength.SHORT to "Short", SwipeLength.MEDIUM to "Medium", SwipeLength.LONG to "Long"),
                    selected = viewer.swipeLength,
                    onSelect = { viewer = viewer.copy(swipeLength = it) },
                    help = "Longer swipes are harder to make by accident."
                )
            }
            Toggle(
                title = "Ignore touches at the edges",
                help = "Keeps palms, and the system's back gesture, from changing the item.",
                checked = viewer.ignoreEdges,
                onChange = { viewer = viewer.copy(ignoreEdges = it) }
            )
            Toggle(
                title = "Go back twice to leave",
                help = "The first back gesture only shows a reminder. The arrow on screen always leaves at once.",
                checked = viewer.confirmExit,
                onChange = { viewer = viewer.copy(confirmExit = it) }
            )
            Help("To switch off all touches for a while, use the lock at the top of the viewer.")

            HorizontalDivider(Modifier.padding(vertical = 4.dp))
            SectionLabel("Videos")
            Toggle(
                title = "Play automatically",
                checked = viewer.videoAutoplay,
                onChange = { viewer = viewer.copy(videoAutoplay = it) }
            )
            Toggle(
                title = "Start without sound",
                help = "Turn it on in the viewer, or just press the volume-up key.",
                checked = viewer.videoMuted,
                onChange = { viewer = viewer.copy(videoMuted = it) }
            )
            Choice(
                title = "When a video ends",
                options = listOf(VideoEnd.LOOP to "Repeat it", VideoEnd.NEXT to "Go on", VideoEnd.STOP to "Stop"),
                selected = viewer.videoEnd,
                onSelect = { viewer = viewer.copy(videoEnd = it) }
            )
            if (viewer.navigateBy.taps) {
                Choice(
                    title = "Tapping a video",
                    options = listOf(false to "Shows controls", true to "Changes the item"),
                    selected = viewer.tapVideoNavigates,
                    onSelect = { viewer = viewer.copy(tapVideoNavigates = it) },
                    help = if (viewer.tapVideoNavigates) "Hold to show the controls." else "Double-tap a side to jump 10 seconds, or the middle to pause."
                )
            }
            Toggle(
                title = "Hold for double speed",
                checked = viewer.holdToSpeedUp,
                onChange = { viewer = viewer.copy(holdToSpeedUp = it) }
            )

            HorizontalDivider(Modifier.padding(vertical = 4.dp))
            SectionLabel("Downloads")
            Text("Look ahead: ${prefetch.roundToInt()} items", style = MaterialTheme.typography.bodyLarge)
            Slider(
                value = prefetch,
                onValueChange = { prefetch = it },
                valueRange = 0f..AppSettings.MAX_PREFETCH.toFloat(),
                steps = AppSettings.MAX_PREFETCH - 1
            )
            Help("Upcoming images, and the start of the next two videos, are fetched in the background so they appear " +
                    "at once. Higher values use more data and battery. 0 turns it off.")
            Toggle(
                title = "Load videos ahead on mobile data",
                help = "Otherwise only on Wi-Fi. The video you are watching always loads.",
                checked = viewer.preloadOnMobileData,
                onChange = { viewer = viewer.copy(preloadOnMobileData = it) }
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(onClick = { onClearDownloads { cleared = true } }, enabled = !cleared) {
                    Text(if (cleared) "Downloads deleted" else "Delete downloads")
                }
            }
            Help("Removes the images and videos kept on this phone to save data. The server keeps the originals.")

            HorizontalDivider(Modifier.padding(vertical = 4.dp))
            SectionLabel("Appearance")
            Toggle(title = "Dark theme", checked = dark, onChange = { dark = it })
            Spacer(Modifier.height(24.dp))
        }
    }
}

/** A switch with its label; the whole row can be tapped. */
@Composable
private fun Toggle(title: String, checked: Boolean, onChange: (Boolean) -> Unit, help: String? = null) {
    Row(
        Modifier.fillMaxWidth().toggleable(value = checked, role = Role.Switch, onValueChange = onChange),
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (help != null) Help(help)
        }
        Switch(checked = checked, onCheckedChange = null)
    }
}

/** One of a few options, all visible at once. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun <T> Choice(title: String, options: List<Pair<T, String>>, selected: T, onSelect: (T) -> Unit, help: String? = null) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, style = MaterialTheme.typography.bodyLarge)
        SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
            options.forEachIndexed { index, (value, text) ->
                SegmentedButton(
                    selected = value == selected,
                    onClick = { onSelect(value) },
                    shape = SegmentedButtonDefaults.itemShape(index, options.size),
                    icon = {}
                ) { Text(text, maxLines = 1) }
            }
        }
        if (help != null) Help(help)
    }
}

@Composable
private fun Help(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun SectionLabel(text: String) {
    Text(text, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
}
