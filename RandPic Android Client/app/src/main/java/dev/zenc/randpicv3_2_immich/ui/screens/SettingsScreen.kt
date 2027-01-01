package dev.zenc.randpicv3_2_immich.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.zenc.randpicv3_2_immich.network.ImmichApi
import dev.zenc.randpicv3_2_immich.network.SmbHelper
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory

@Composable
fun SettingsScreen(
    initialUrl: String,
    initialApiKey: String,
    initialNetworkRoot: String,
    initialNetworkUser: String,
    initialNetworkPass: String,
    initialDarkTheme: Boolean,
    initialPreloadBuffer: Int,
    onSaveSettings: (String, String, String, String, String, Boolean, Int) -> Unit,
    onBack: () -> Unit
) {
    var url by remember { mutableStateOf(initialUrl) }
    var apiKey by remember { mutableStateOf(initialApiKey) }
    var networkRoot by remember { mutableStateOf(initialNetworkRoot) }
    var networkUser by remember { mutableStateOf(initialNetworkUser) }
    var networkPass by remember { mutableStateOf(initialNetworkPass) }
    var darkTheme by remember { mutableStateOf(initialDarkTheme) }
    var preloadBuffer by remember { mutableStateOf(initialPreloadBuffer.toFloat()) }

    val scope = rememberCoroutineScope()
    var isTestingImmich by remember { mutableStateOf(false) }
    var isTestingNetwork by remember { mutableStateOf(false) }
    var dialogMessage by remember { mutableStateOf<String?>(null) }
    var dialogTitle by remember { mutableStateOf("") }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        verticalArrangement = Arrangement.Top,
        horizontalAlignment = Alignment.Start
    ) {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Settings", fontSize = 24.sp, color = MaterialTheme.colorScheme.onBackground)
            TextButton(onClick = onBack) { Text("Done") }
        }
        Spacer(modifier = Modifier.height(24.dp))

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Dark Theme", fontSize = 16.sp, color = MaterialTheme.colorScheme.onBackground)
            Switch(checked = darkTheme, onCheckedChange = { darkTheme = it })
        }
        Spacer(modifier = Modifier.height(24.dp))

        Text("Slideshow Performance", fontSize = 16.sp, color = MaterialTheme.colorScheme.primary)
        Spacer(modifier = Modifier.height(8.dp))
        Text("Network Preload Buffer: ${preloadBuffer.toInt()} images", fontSize = 14.sp, color = MaterialTheme.colorScheme.onBackground)
        Slider(
            value = preloadBuffer,
            onValueChange = { preloadBuffer = it },
            valueRange = 0f..100f,
            steps = 99,
            modifier = Modifier.fillMaxWidth()
        )
        Text("Preloads surrounding items (0 = disabled, max = 100)", fontSize = 12.sp, color = MaterialTheme.colorScheme.onBackground.copy(alpha = 0.6f))
        Spacer(modifier = Modifier.height(24.dp))

        Text("Immich Server Configuration", fontSize = 16.sp, color = MaterialTheme.colorScheme.primary)
        Spacer(modifier = Modifier.height(8.dp))
        OutlinedTextField(
            value = url,
            onValueChange = { url = it },
            label = { Text("Server URL (e.g. https://immich.home.arpa)") },
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(modifier = Modifier.height(12.dp))
        OutlinedTextField(
            value = apiKey,
            onValueChange = { apiKey = it },
            label = { Text("API Key") },
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(modifier = Modifier.height(12.dp))

        Button(
            onClick = {
                isTestingImmich = true
                scope.launch(Dispatchers.IO) {
                    try {
                        val cleanUrl = url.trim().removeSuffix("/")
                        val retrofit = Retrofit.Builder()
                            .baseUrl("$cleanUrl/")
                            .addConverterFactory(GsonConverterFactory.create())
                            .build()
                        val api = retrofit.create(ImmichApi::class.java)
                        val albums = api.getAlbums(apiKey.trim())
                        withContext(Dispatchers.Main) {
                            isTestingImmich = false
                            dialogTitle = "Immich Connected"
                            dialogMessage = "Successfully connected to Immich! Found ${albums.size} albums."
                        }
                    } catch (e: Exception) {
                        withContext(Dispatchers.Main) {
                            isTestingImmich = false
                            dialogTitle = "Immich Connection Failed"
                            dialogMessage = "Could not connect: ${e.localizedMessage ?: "Unknown error"}"
                        }
                    }
                }
            },
            enabled = url.isNotBlank() && apiKey.isNotBlank() && !isTestingImmich,
            modifier = Modifier.fillMaxWidth()
        ) {
            if (isTestingImmich) {
                CircularProgressIndicator(modifier = Modifier.size(20.dp), color = MaterialTheme.colorScheme.onPrimary, strokeWidth = 2.dp)
                Spacer(modifier = Modifier.width(8.dp))
            }
            Text(if (isTestingImmich) "Testing Immich..." else "Test Immich Connection")
        }

        Spacer(modifier = Modifier.height(24.dp))
        Text("Network Storage (Samba / SMB) Configuration", fontSize = 16.sp, color = MaterialTheme.colorScheme.primary)
        Spacer(modifier = Modifier.height(8.dp))
        OutlinedTextField(
            value = networkRoot,
            onValueChange = { networkRoot = it },
            label = { Text("SMB Share URL (e.g. smb://192.168.1.50/share)") },
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(modifier = Modifier.height(12.dp))
        OutlinedTextField(
            value = networkUser,
            onValueChange = { networkUser = it },
            label = { Text("Username (optional)") },
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(modifier = Modifier.height(12.dp))
        OutlinedTextField(
            value = networkPass,
            onValueChange = { networkPass = it },
            label = { Text("Password (optional)") },
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(modifier = Modifier.height(12.dp))

        Button(
            onClick = {
                isTestingNetwork = true
                scope.launch(Dispatchers.IO) {
                    val result = SmbHelper.testSmbConnection(networkRoot.trim(), networkUser.trim(), networkPass.trim())
                    withContext(Dispatchers.Main) {
                        isTestingNetwork = false
                        dialogTitle = if (result.isSuccess) "SMB Connected Successfully" else "SMB Connection Failed"
                        dialogMessage = if (result.isSuccess) {
                            "Successfully connected to Samba share! Found ${result.getOrNull()} items at path root."
                        } else {
                            "Connection Error: ${result.exceptionOrNull()?.localizedMessage ?: "Check credentials or server IP"}"
                        }
                    }
                }
            },
            enabled = networkRoot.isNotBlank() && !isTestingNetwork,
            modifier = Modifier.fillMaxWidth()
        ) {
            if (isTestingNetwork) {
                CircularProgressIndicator(modifier = Modifier.size(20.dp), color = MaterialTheme.colorScheme.onPrimary, strokeWidth = 2.dp)
                Spacer(modifier = Modifier.width(8.dp))
            }
            Text(if (isTestingNetwork) "Verifying Share..." else "Test Network Connection")
        }

        Spacer(modifier = Modifier.height(32.dp))

        Button(
            onClick = {
                onSaveSettings(
                    url.trim().removeSuffix("/"),
                    apiKey.trim(),
                    networkRoot.trim(),
                    networkUser.trim(),
                    networkPass.trim(),
                    darkTheme,
                    preloadBuffer.toInt()
                )
            },
            modifier = Modifier.fillMaxWidth()
        ) {
            Text("Save Changes")
        }
    }

    if (dialogMessage != null) {
        AlertDialog(
            onDismissRequest = { dialogMessage = null },
            title = { Text(dialogTitle) },
            text = { Text(dialogMessage!!) },
            confirmButton = {
                TextButton(onClick = { dialogMessage = null }) {
                    Text("OK")
                }
            }
        )
    }
}