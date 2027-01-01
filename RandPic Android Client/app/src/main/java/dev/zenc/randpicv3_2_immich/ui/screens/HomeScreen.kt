package dev.zenc.randpicv3_2_immich.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.zenc.randpicv3_2_immich.data.Playlist

@Composable
fun HomeScreen(
    playlists: List<Playlist>,
    hasImmichConfigured: Boolean,
    onOpenSettings: () -> Unit,
    onCreatePlaylist: () -> Unit,
    onEditPlaylist: (Playlist) -> Unit, // Added callback for editing
    onPlayPlaylist: (Playlist) -> Unit,
    onDeletePlaylist: (Playlist) -> Unit,
    onResetConfig: () -> Unit
) {
    var playlistToDelete by remember { mutableStateOf<Playlist?>(null) }

    Scaffold(
        topBar = {
            Row(
                modifier = Modifier.fillMaxWidth().padding(16.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("RandPic Playlists", fontSize = 22.sp, color = MaterialTheme.colorScheme.onBackground)
                IconButton(onClick = onOpenSettings) {
                    Icon(Icons.Default.Settings, contentDescription = "Settings")
                }
            }
        },
        floatingActionButton = {
            FloatingActionButton(onClick = onCreatePlaylist) {
                Icon(Icons.Default.Add, contentDescription = "Create Playlist")
            }
        }
    ) { padding ->
        Box(modifier = Modifier.fillMaxSize().padding(padding)) {
            if (playlists.isEmpty()) {
                Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    Text("No playlists yet. Tap '+' to create one!", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            } else {
                LazyColumn(modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
                    items(playlists) { playlist ->
                        Card(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 6.dp)
                                .clickable { onPlayPlaylist(playlist) },
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(16.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(playlist.name, fontSize = 18.sp, color = MaterialTheme.colorScheme.onSurface)
                                    Spacer(modifier = Modifier.height(4.dp))
                                    Text("${playlist.sourceItems.size} sources included", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }

                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    // Edit Button
                                    IconButton(onClick = { onEditPlaylist(playlist) }) {
                                        Icon(Icons.Default.Edit, contentDescription = "Edit Playlist", tint = MaterialTheme.colorScheme.primary)
                                    }
                                    // Delete Button
                                    IconButton(onClick = { playlistToDelete = playlist }) {
                                        Icon(Icons.Default.Delete, contentDescription = "Delete Playlist", tint = MaterialTheme.colorScheme.error)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            if (playlistToDelete != null) {
                AlertDialog(
                    onDismissRequest = { playlistToDelete = null },
                    title = { Text("Delete Playlist") },
                    text = { Text("Are you sure you want to delete '${playlistToDelete?.name}'?") },
                    confirmButton = {
                        TextButton(onClick = {
                            playlistToDelete?.let { onDeletePlaylist(it) }
                            playlistToDelete = null
                        }) {
                            Text("Delete", color = MaterialTheme.colorScheme.error)
                        }
                    },
                    dismissButton = {
                        TextButton(onClick = { playlistToDelete = null }) {
                            Text("Cancel")
                        }
                    }
                )
            }
        }
    }
}