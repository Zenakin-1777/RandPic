package dev.zenc.randpic.network

import android.content.Context
import coil3.ImageLoader
import coil3.disk.DiskCache
import coil3.memory.MemoryCache
import coil3.network.okhttp.OkHttpNetworkFetcherFactory
import coil3.request.crossfade
import okio.Path.Companion.toOkioPath

/**
 * Coil image loader that downloads through the signed OkHttp client.
 *
 * The server sends ETag and Cache-Control headers, so Coil's disk cache keeps the
 * original files (keyed by URL, which embeds the index generation) and revalidates cheaply.
 */
fun buildImageLoader(context: Context, client: ImgServeClient): ImageLoader =
    ImageLoader.Builder(context)
        .components { add(OkHttpNetworkFetcherFactory(callFactory = { client.http })) }
        .memoryCache { MemoryCache.Builder().maxSizePercent(context, 0.25).build() }
        .diskCache {
            DiskCache.Builder()
                .directory(context.cacheDir.resolve("images").toOkioPath())
                .maxSizeBytes(768L * 1024 * 1024)
                .build()
        }
        .crossfade(false)
        .build()
