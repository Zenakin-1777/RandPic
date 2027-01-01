package dev.zenc.randpicv3_2_immich.ui.screens

import android.net.Uri
import android.util.Log
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.documentfile.provider.DocumentFile
import coil.compose.AsyncImage
import coil.request.ImageRequest
import dev.zenc.randpicv3_2_immich.data.Playlist
import dev.zenc.randpicv3_2_immich.data.SecureStorage
import dev.zenc.randpicv3_2_immich.data.SourceType
import dev.zenc.randpicv3_2_immich.network.ImmichApi
import dev.zenc.randpicv3_2_immich.network.SmbHelper
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.Collections
import java.util.LinkedHashMap

@Composable
fun LoadingSlideshowScreen(
    baseUrl: String,
    apiKey: String,
    playlist: Playlist,
    onLoaded: (List<String>) -> Unit,
    onError: () -> Unit
) {
    val context = LocalContext.current
    var progressText by remember { mutableStateOf("Initializing playlist sources...") }
    var showErrorDialog by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(Unit) {
        scope.launch(Dispatchers.IO) {
            try {
                val cleanBaseUrl = baseUrl.trimEnd('/')
                val retrofit = Retrofit.Builder()
                    .baseUrl("$cleanBaseUrl/")
                    .addConverterFactory(GsonConverterFactory.create())
                    .build()
                val api = retrofit.create(ImmichApi::class.java)

                val allImageReferences = mutableListOf<String>()
                val networkUser = SecureStorage.getNetworkUser(context)
                val networkPass = SecureStorage.getNetworkPass(context)

                for (source in playlist.sourceItems) {
                    if (source.sourceType == SourceType.IMMICH) {
                        val endPage = source.startPage + source.numPages
                        for (page in source.startPage..endPage) {
                            withContext(Dispatchers.Main) {
                                progressText = "Fetching ${source.displayName} (page $page)..."
                            }

                            try {
                                val response = api.searchAssetsByAlbum(
                                    apiKey = apiKey,
                                    request = dev.zenc.randpicv3_2_immich.data.AssetSearchRequest(
                                        albumIds = listOf(source.sourceId),
                                        size = 1000,
                                        page = page
                                    )
                                )

                                val items = response.assets?.items ?: emptyList()
                                Log.d("ImmichDebug", "Fetched page $page for album ${source.sourceId}: found ${items.size} items")

                                if (items.isEmpty()) break

                                val imageIds = items.filter {
                                    it.type.equals("IMAGE", ignoreCase = true) || it.type.equals("EXIF", ignoreCase = true) || it.type.isNullOrEmpty()
                                }.map { "immich:${it.id}" }

                                allImageReferences.addAll(imageIds)

                                if (items.size < 1000) break
                            } catch (e: Exception) {
                                Log.e("ImmichDebug", "Failed fetching page $page for album ${source.sourceId}", e)
                                break
                            }
                        }
                    } else if (source.sourceType == SourceType.LOCAL) {
                        withContext(Dispatchers.Main) {
                            progressText = "Scanning local folder recursively..."
                        }
                        try {
                            val uri = Uri.parse(source.sourceId)
                            val rootDoc = DocumentFile.fromTreeUri(context, uri)
                            if (rootDoc != null) {
                                val localPaths = mutableListOf<String>()
                                fun scanFolder(dir: DocumentFile) {
                                    for (file in dir.listFiles()) {
                                        if (file.isDirectory) {
                                            scanFolder(file)
                                        } else if (file.isFile) {
                                            val name = file.name?.lowercase() ?: ""
                                            val mime = file.type ?: ""
                                            if (mime.startsWith("image/") || name.endsWith(".jpg") || name.endsWith(".jpeg") || name.endsWith(".png") || name.endsWith(".webp")) {
                                                localPaths.add("local:${file.uri}")
                                            }
                                        }
                                    }
                                }
                                scanFolder(rootDoc)
                                allImageReferences.addAll(localPaths)
                            }
                        } catch (e: Exception) {
                            Log.e("RandPicLocal", "Error scanning local directory", e)
                        }
                    } else if (source.sourceType == SourceType.NETWORK) {
                        withContext(Dispatchers.Main) {
                            progressText = "Scanning SMB share recursively..."
                        }
                        try {
                            val smbImages = SmbHelper.listSmbImagesRecursive(source.sourceId, networkUser, networkPass, source.relativePath)
                            val formattedSmb = smbImages.map { "smb:$it" }
                            allImageReferences.addAll(formattedSmb)
                        } catch (e: Exception) {
                            Log.e("RandPicSMB", "Error scanning SMB share", e)
                        }
                    }
                }

                val randomizedRefs = allImageReferences.shuffled()
                Log.d("RandPicDebug", "Loaded ${randomizedRefs.size} total items for slideshow.")

                withContext(Dispatchers.Main) {
                    if (randomizedRefs.isNotEmpty()) {
                        onLoaded(randomizedRefs)
                    } else {
                        showErrorDialog = true
                    }
                }
            } catch (e: Exception) {
                Log.e("RandPicDebug", "Error loading slideshow", e)
                withContext(Dispatchers.Main) {
                    onError()
                }
            }
        }
    }

    Box(
        modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.padding(24.dp)) {
            CircularProgressIndicator(color = MaterialTheme.colorScheme.primary)
            Spacer(modifier = Modifier.height(24.dp))
            Text(text = progressText, color = MaterialTheme.colorScheme.onBackground, fontSize = 16.sp)
        }
    }

    if (showErrorDialog) {
        AlertDialog(
            onDismissRequest = { onError() },
            title = { Text("No Images Found") },
            text = { Text("No image assets could be found in the selected playlist sources or subfolders. Please check your source configurations.") },
            confirmButton = {
                TextButton(onClick = { onError() }) {
                    Text("OK")
                }
            }
        )
    }
}

@Composable
fun SlideshowScreen(baseUrl: String, apiKey: String, rawAssetIds: List<String>, onBack: () -> Unit) {
    val assetRefs = remember(rawAssetIds) { rawAssetIds.shuffled() }
    var currentIndex by remember { mutableStateOf(0) }

    val context = LocalContext.current
    val networkUser = remember { SecureStorage.getNetworkUser(context) }
    val networkPass = remember { SecureStorage.getNetworkPass(context) }
    val preloadBuffer = remember { SecureStorage.getPreloadBufferSize(context) }

    val smbBytesMap = remember {
        Collections.synchronizedMap(object : LinkedHashMap<String, ByteArray>(120, 0.75f, true) {
            override fun removeEldestEntry(eldest: Map.Entry<String, ByteArray>): Boolean {
                return size > 200 // Cap memory cache limit
            }
        })
    }

    var currentSmbBytes by remember { mutableStateOf<ByteArray?>(null) }
    var isLoadingCurrent by remember { mutableStateOf(false) }

    // Asynchronously load current item & sequentially preload closest indices first
    LaunchedEffect(currentIndex, assetRefs) {
        if (assetRefs.isEmpty()) return@LaunchedEffect
        val currentRef = assetRefs[currentIndex]

        if (currentRef.startsWith("smb:")) {
            val smbPath = currentRef.removePrefix("smb:")
            if (smbBytesMap.containsKey(smbPath)) {
                currentSmbBytes = smbBytesMap[smbPath]
                isLoadingCurrent = false
            } else {
                isLoadingCurrent = true
                withContext(Dispatchers.IO) {
                    val bytes = SmbHelper.fetchSmbImageBytes(smbPath, networkUser, networkPass)
                    if (bytes != null) {
                        smbBytesMap[smbPath] = bytes
                    }
                    withContext(Dispatchers.Main) {
                        currentSmbBytes = bytes
                        isLoadingCurrent = false
                    }
                }
            }
        } else {
            // Non-SMB assets (Immich / Local) render directly via URI/URL
            isLoadingCurrent = false
        }

        // Proximity preloader (closest distance first: +1, -1, +2, -2, ...)
        if (preloadBuffer > 0) {
            launch(Dispatchers.IO) {
                val targets = mutableListOf<Int>()
                for (d in 1..preloadBuffer) {
                    targets.add((currentIndex + d) % assetRefs.size)
                    targets.add((currentIndex - d + assetRefs.size) % assetRefs.size)
                }

                for (targetIndex in targets) {
                    val ref = assetRefs.getOrNull(targetIndex) ?: continue
                    if (ref.startsWith("smb:")) {
                        val smbPath = ref.removePrefix("smb:")
                        if (!smbBytesMap.containsKey(smbPath)) {
                            val bytes = SmbHelper.fetchSmbImageBytes(smbPath, networkUser, networkPass)
                            if (bytes != null) {
                                smbBytesMap[smbPath] = bytes
                            }
                        }
                    }
                }
            }
        }
    }

    val currentRef = assetRefs.getOrElse(currentIndex) { "" }
    val imageUrl: Any = remember(currentRef, currentSmbBytes) {
        when {
            currentRef.startsWith("immich:") -> {
                val assetId = currentRef.removePrefix("immich:")
                val cleanBase = baseUrl.trimEnd('/')
                // Immich v3.2.2 endpoint format
                "$cleanBase/api/assets/$assetId/thumbnail?size=WEBP_MEDIUM"
            }
            currentRef.startsWith("local:") -> {
                Uri.parse(currentRef.removePrefix("local:"))
            }
            currentRef.startsWith("smb:") -> {
                currentSmbBytes ?: ""
            }
            else -> ""
        }
    }

    val imageLoader = remember(apiKey) {
        coil.ImageLoader.Builder(context)
            .okHttpClient {
                okhttp3.OkHttpClient.Builder()
                    .addInterceptor { chain ->
                        val original = chain.request()
                        val requestUrl = original.url.toString()
                        if (requestUrl.contains("/api/assets/")) {
                            val requestWithAuth = original.newBuilder()
                                .header("x-api-key", apiKey)
                                .build()
                            chain.proceed(requestWithAuth)
                        } else {
                            chain.proceed(original)
                        }
                    }
                    .build()
            }
            .crossfade(false)
            .build()
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
    ) {
        val hasValidRef = assetRefs.isNotEmpty() && currentRef.isNotEmpty()

        if (hasValidRef && !isLoadingCurrent) {
            AsyncImage(
                model = ImageRequest.Builder(context)
                    .data(imageUrl)
                    .build(),
                imageLoader = imageLoader,
                contentDescription = "Slideshow Image",
                contentScale = ContentScale.Fit,
                modifier = Modifier
                    .fillMaxSize()
                    .clickable {
                        if (assetRefs.isNotEmpty()) {
                            currentIndex = (currentIndex + 1) % assetRefs.size
                        }
                    }
            )
        } else if (isLoadingCurrent) {
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = Color.White)
            }
        }

        // Navigation tap target on left side of screen
        Box(
            modifier = Modifier
                .fillMaxHeight()
                .fillMaxWidth(0.3f)
                .align(Alignment.CenterStart)
                .clickable {
                    if (assetRefs.isNotEmpty()) {
                        currentIndex = if (currentIndex > 0) currentIndex - 1 else assetRefs.size - 1
                    }
                }
        )

        Button(
            onClick = onBack,
            modifier = Modifier
                .align(Alignment.TopStart)
                .padding(16.dp),
            colors = ButtonDefaults.buttonColors(containerColor = Color.Black.copy(alpha = 0.6f))
        ) {
            Text("Back to Home", color = Color.White)
        }

        Text(
            text = if (assetRefs.isNotEmpty()) "${currentIndex + 1} / ${assetRefs.size}" else "No images",
            color = Color.White,
            fontSize = 16.sp,
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .padding(16.dp)
                .background(Color.Black.copy(alpha = 0.5f))
                .padding(horizontal = 8.dp, vertical = 4.dp)
        )
    }
}