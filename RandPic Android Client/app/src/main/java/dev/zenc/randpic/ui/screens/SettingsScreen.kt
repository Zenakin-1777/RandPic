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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.zenc.randpic.data.AppSettings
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
    onSave: (url: String, secret: String, dark: Boolean, prefetch: Int) -> Unit,
    onBack: () -> Unit
) {
    var url by rememberSaveable { mutableStateOf(initialUrl) }
    var secret by remember { mutableStateOf(initialSecret) } // deliberately not saved to instance state
    var showSecret by remember { mutableStateOf(false) }
    var dark by rememberSaveable { mutableStateOf(initialDark) }
    var prefetch by remember { mutableFloatStateOf(initialPrefetch.toFloat()) }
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
                    rescanNote = "Rescan started on the server. New images appear when it finishes."
                }
                val list = client.scopes()
                val images = list.scopes.sumOf { it.count }
                val fmt = NumberFormat.getIntegerInstance()
                probe = Probe.Ok(
                    "Connected. ${list.scopes.size} folder${if (list.scopes.size == 1) "" else "s"}, " +
                        "${fmt.format(images)} images" + if (list.scanning) " (library scan in progress)" else ""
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
                onClick = { onSave(cleanUrl, secret.trim(), dark, prefetch.roundToInt()) },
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
            SectionLabel("Slideshow")
            Text("Download ahead: ${prefetch.roundToInt()} images", style = MaterialTheme.typography.bodyLarge)
            Slider(
                value = prefetch,
                onValueChange = { prefetch = it },
                valueRange = 0f..AppSettings.MAX_PREFETCH.toFloat(),
                steps = AppSettings.MAX_PREFETCH - 1
            )
            Text(
                "Upcoming images are fetched in the background so taps feel instant. Higher values use more data and battery. 0 turns it off.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            HorizontalDivider(Modifier.padding(vertical = 4.dp))
            SectionLabel("Appearance")
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Dark theme", style = MaterialTheme.typography.bodyLarge)
                Switch(checked = dark, onCheckedChange = { dark = it })
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun SectionLabel(text: String) {
    Text(text, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
}
