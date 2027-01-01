package dev.zenc.randpicv3_2_immich.ui.screens

import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.documentfile.provider.DocumentFile
import dev.zenc.randpicv3_2_immich.data.*
import dev.zenc.randpicv3_2_immich.network.ImmichApi
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import kotlin.math.roundToInt

@Composable
fun PlaylistCreationScreen(
    baseUrl: String,
    apiKey: String,
    networkRoot: String,
    initialPlaylist: Playlist? = null, // Optional parameter to support editing
    onSavePlaylist: (Playlist) -> Unit,
    onCancel: () -> Unit
) {
    val context = LocalContext.current
    var playlistName by remember { mutableStateOf(initialPlaylist?.name ?: "") }
    var albums by remember { mutableStateOf<List<Album>>(emptyList()) }
    var isLoadingAlbums by remember { mutableStateOf(true) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var showErrorDialog by remember { mutableStateOf(false) }

    val selectedSources = remember {
        mutableStateMapOf<String, PlaylistSourceItem>().apply {
            initialPlaylist?.sourceItems?.forEach { item ->
                val key = when (item.sourceType) {
                    SourceType.NETWORK -> if (item.sourceId == networkRoot) "network_root_share" else "smb_sub_${item.relativePath}"
                    SourceType.LOCAL -> item.sourceId
                    SourceType.IMMICH -> item.sourceId
                }
                put(key, item)
            }
        }
    }

    val localFolders = remember {
        mutableStateListOf<String>().apply {
            initialPlaylist?.sourceItems?.filter { it.sourceType == SourceType.LOCAL }?.forEach {
                add(it.sourceId)
            }
        }
    }

    val networkSubfolders = remember {
        mutableStateListOf<String>().apply {
            initialPlaylist?.sourceItems?.filter { it.sourceType == SourceType.NETWORK && it.sourceId != networkRoot }?.forEach {
                add(it.relativePath)
            }
        }
    }

    var showAddSmbDialog by remember { mutableStateOf(false) }
    var smbSubInput by remember { mutableStateOf("") }

    val folderPickerLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocumentTree()
    ) { uri ->
        uri?.let {
            try {
                context.contentResolver.takePersistableUriPermission(it, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            } catch (_: Exception) {}

            val docFile = DocumentFile.fromTreeUri(context, it)
            val pathString = docFile?.uri?.toString() ?: it.toString()
            if (!localFolders.contains(pathString)) {
                localFolders.add(pathString)
            }
            // Auto-select the newly added local folder immediately
            selectedSources[pathString] = PlaylistSourceItem(
                sourceId = pathString,
                sourceType = SourceType.LOCAL,
                displayName = pathString,
                relativePath = pathString
            )
        }
    }

    LaunchedEffect(Unit) {
        if (baseUrl.isNotBlank() && apiKey.isNotBlank()) {
            try {
                val retrofit = Retrofit.Builder()
                    .baseUrl("$baseUrl/")
                    .addConverterFactory(GsonConverterFactory.create())
                    .build()
                albums = retrofit.create(ImmichApi::class.java).getAlbums(apiKey)
            } catch (e: Exception) {
                loadError = e.localizedMessage ?: "Failed to fetch albums"
                showErrorDialog = true
            }
        }
        isLoadingAlbums = false
    }

    Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text(if (initialPlaylist == null) "Create Playlist" else "Edit Playlist", fontSize = 22.sp, color = MaterialTheme.colorScheme.onBackground)
            TextButton(onClick = onCancel) { Text("Cancel") }
        }
        Spacer(modifier = Modifier.height(12.dp))

        OutlinedTextField(
            value = playlistName,
            onValueChange = { playlistName = it },
            label = { Text("Playlist Name") },
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(modifier = Modifier.height(16.dp))

        if (networkRoot.isNotBlank()) {
            OutlinedButton(
                onClick = { showAddSmbDialog = true },
                modifier = Modifier.fillMaxWidth()
            ) {
                Icon(Icons.Default.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(modifier = Modifier.width(8.dp))
                Text("Add SMB Subfolder")
            }
            Spacer(modifier = Modifier.height(8.dp))
        }

        OutlinedButton(
            onClick = { folderPickerLauncher.launch(null) },
            modifier = Modifier.fillMaxWidth()
        ) {
            Icon(Icons.Default.Add, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(modifier = Modifier.width(8.dp))
            Text("Add Local Folder")
        }

        Spacer(modifier = Modifier.height(12.dp))

        Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
            if (isLoadingAlbums) {
                Column(
                    modifier = Modifier.align(Alignment.Center),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    CircularProgressIndicator()
                    Spacer(modifier = Modifier.height(12.dp))
                    Text("Loading available albums...", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp)
                }
            } else {
                LazyColumn(modifier = Modifier.fillMaxSize()) {
                    if (networkRoot.isNotBlank()) {
                        item {
                            Text("Network Storage Subfolders", fontSize = 14.sp, color = MaterialTheme.colorScheme.secondary, modifier = Modifier.padding(vertical = 4.dp))
                        }
                        item {
                            val sourceKey = "network_root_share"
                            val isSelected = selectedSources.containsKey(sourceKey)
                            Card(
                                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth().padding(12.dp),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Checkbox(
                                        checked = isSelected,
                                        onCheckedChange = { checked ->
                                            if (checked) {
                                                selectedSources[sourceKey] = PlaylistSourceItem(
                                                    sourceId = networkRoot,
                                                    sourceType = SourceType.NETWORK,
                                                    displayName = "SMB Root: $networkRoot",
                                                    relativePath = ""
                                                )
                                            } else {
                                                selectedSources.remove(sourceKey)
                                            }
                                        }
                                    )
                                    Text("Root Share: $networkRoot", fontSize = 13.sp, modifier = Modifier.weight(1f))
                                }
                            }
                        }

                        items(networkSubfolders) { subpath ->
                            val sourceKey = "smb_sub_$subpath"
                            val isSelected = selectedSources.containsKey(sourceKey)
                            Card(
                                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth().padding(12.dp),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Checkbox(
                                        checked = isSelected,
                                        onCheckedChange = { checked ->
                                            if (checked) {
                                                val cleanRoot = networkRoot.removeSuffix("/")
                                                val cleanSub = subpath.removePrefix("/")
                                                val fullSmbPath = "$cleanRoot/$cleanSub"
                                                selectedSources[sourceKey] = PlaylistSourceItem(
                                                    sourceId = fullSmbPath,
                                                    sourceType = SourceType.NETWORK,
                                                    displayName = "SMB: $subpath",
                                                    relativePath = cleanSub
                                                )
                                            } else {
                                                selectedSources.remove(sourceKey)
                                            }
                                        }
                                    )
                                    Text("Subfolder: / $subpath", fontSize = 13.sp, modifier = Modifier.weight(1f))
                                }
                            }
                        }
                    }

                    item {
                        Spacer(modifier = Modifier.height(8.dp))
                        Text("Immich Albums", fontSize = 14.sp, color = MaterialTheme.colorScheme.secondary, modifier = Modifier.padding(vertical = 4.dp))
                    }
                    if (baseUrl.isBlank() || apiKey.isBlank()) {
                        item {
                            Text("Immich server not configured.", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                        }
                    } else if (albums.isEmpty()) {
                        item {
                            Text("No Immich albums found.", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                        }
                    } else {
                        items(albums) { album ->
                            val isSelected = selectedSources.containsKey(album.id)
                            val currentItem = selectedSources[album.id]

                            Card(
                                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                            ) {
                                Column(modifier = Modifier.padding(12.dp)) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.weight(1f)) {
                                            Checkbox(
                                                checked = isSelected,
                                                onCheckedChange = { checked ->
                                                    if (checked) {
                                                        selectedSources[album.id] = PlaylistSourceItem(
                                                            sourceId = album.id,
                                                            sourceType = SourceType.IMMICH,
                                                            displayName = album.albumName ?: "Untitled Album",
                                                            startPage = 1,
                                                            numPages = 1
                                                        )
                                                    } else {
                                                        selectedSources.remove(album.id)
                                                    }
                                                }
                                            )
                                            Text(album.albumName ?: "Untitled Album", fontSize = 14.sp)
                                        }
                                    }

                                    if (isSelected && currentItem != null) {
                                        Spacer(modifier = Modifier.height(8.dp))
                                        var startPage by remember { mutableStateOf(currentItem.startPage.toFloat()) }
                                        var numPages by remember { mutableStateOf(currentItem.numPages.toFloat()) }
                                        val maxPages = ((album.assetCount ?: 1000) / 1000).coerceAtLeast(1).toFloat()

                                        Text("Start Page: ${startPage.roundToInt()}", fontSize = 12.sp)
                                        Slider(
                                            value = startPage,
                                            onValueChange = {
                                                startPage = it
                                                selectedSources[album.id] = currentItem.copy(startPage = it.roundToInt())
                                            },
                                            valueRange = 1f..maxPages
                                        )
                                        Text("Number of Pages: ${numPages.roundToInt()}", fontSize = 12.sp)
                                        Slider(
                                            value = numPages,
                                            onValueChange = {
                                                numPages = it
                                                selectedSources[album.id] = currentItem.copy(numPages = it.roundToInt())
                                            },
                                            valueRange = 1f..5f
                                        )
                                    }
                                }
                            }
                        }
                    }

                    item {
                        Spacer(modifier = Modifier.height(12.dp))
                        Text("Local / Device Folders", fontSize = 14.sp, color = MaterialTheme.colorScheme.secondary, modifier = Modifier.padding(vertical = 4.dp))
                    }
                    if (localFolders.isEmpty()) {
                        item {
                            Text("No local folders chosen yet.", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                        }
                    } else {
                        items(localFolders) { folderUri ->
                            val isSelected = selectedSources.containsKey(folderUri)
                            Card(
                                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Checkbox(
                                        checked = isSelected,
                                        onCheckedChange = { checked ->
                                            if (checked) {
                                                selectedSources[folderUri] = PlaylistSourceItem(
                                                    sourceId = folderUri,
                                                    sourceType = SourceType.LOCAL,
                                                    displayName = folderUri,
                                                    relativePath = folderUri
                                                )
                                            } else {
                                                selectedSources.remove(folderUri)
                                            }
                                        }
                                    )
                                    Text("Folder: $folderUri", fontSize = 11.sp, modifier = Modifier.weight(1f))
                                }
                            }
                        }
                    }
                }
            }
        }

        Spacer(modifier = Modifier.height(16.dp))
        Button(
            onClick = {
                if (playlistName.isNotBlank() && selectedSources.isNotEmpty()) {
                    val updatedPlaylist = Playlist(
                        id = initialPlaylist?.id ?: System.currentTimeMillis().toString(), // Keep ID if editing, generate new if creating
                        name = playlistName.trim(),
                        sourceItems = selectedSources.values.toList()
                    )
                    onSavePlaylist(updatedPlaylist)
                }
            },
            enabled = playlistName.isNotBlank() && selectedSources.isNotEmpty(),
            modifier = Modifier.fillMaxWidth()
        ) {
            Text(if (initialPlaylist == null) "Save & Create Playlist" else "Save Changes")
        }
    }

    if (showAddSmbDialog) {
        AlertDialog(
            onDismissRequest = { showAddSmbDialog = false },
            title = { Text("Add SMB Subfolder") },
            text = {
                Column {
                    Text("Enter subfolder path relative to root share (e.g., Photos/2026):", fontSize = 13.sp)
                    Spacer(modifier = Modifier.height(8.dp))
                    OutlinedTextField(
                        value = smbSubInput,
                        onValueChange = { smbSubInput = it },
                        label = { Text("Subfolder path") },
                        modifier = Modifier.fillMaxWidth()
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    if (smbSubInput.isNotBlank()) {
                        val cleaned = smbSubInput.trim()
                        if (!networkSubfolders.contains(cleaned)) {
                            networkSubfolders.add(cleaned)
                        }
                        smbSubInput = ""
                        showAddSmbDialog = false

                        // Auto-select the newly added SMB subfolder immediately
                        val cleanRoot = networkRoot.removeSuffix("/")
                        val cleanSub = cleaned.removePrefix("/")
                        val fullSmbPath = "$cleanRoot/$cleanSub"
                        val sourceKey = "smb_sub_$cleaned"
                        selectedSources[sourceKey] = PlaylistSourceItem(
                            sourceId = fullSmbPath,
                            sourceType = SourceType.NETWORK,
                            displayName = "SMB: $cleaned",
                            relativePath = cleanSub
                        )
                    }
                }) {
                    Text("Add")
                }
            },
            dismissButton = {
                TextButton(onClick = { showAddSmbDialog = false }) {
                    Text("Cancel")
                }
            }
        )
    }

    if (showErrorDialog && loadError != null) {
        AlertDialog(
            onDismissRequest = { showErrorDialog = false },
            title = { Text("Failed to Load Albums") },
            text = { Text("Could not connect to Immich server: $loadError") },
            confirmButton = {
                TextButton(onClick = { showErrorDialog = false }) {
                    Text("OK")
                }
            }
        )
    }
}