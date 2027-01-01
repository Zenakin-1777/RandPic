package dev.zenc.randpicv3_2_immich.network

import dev.zenc.randpicv3_2_immich.data.Album
import dev.zenc.randpicv3_2_immich.data.AssetSearchRequest
import dev.zenc.randpicv3_2_immich.data.AssetSearchResponse
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST

interface ImmichApi {
    @GET("api/albums")
    suspend fun getAlbums(@Header("x-api-key") apiKey: String): List<Album>

    @POST("api/search/metadata")
    suspend fun searchAssetsByAlbum(
        @Header("x-api-key") apiKey: String,
        @Body request: AssetSearchRequest
    ): AssetSearchResponse
}