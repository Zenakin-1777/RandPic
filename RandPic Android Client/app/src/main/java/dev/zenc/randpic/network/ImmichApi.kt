package dev.zenc.randpic.network

import dev.zenc.randpic.data.Album
import dev.zenc.randpic.data.AssetSearchRequest
import dev.zenc.randpic.data.AssetSearchResponse
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST

interface ImmichApi {
    @GET("api/users/me")
    suspend fun getMyUser(@Header("x-api-key") apiKey: String): Map<String, Any>

    @GET("api/albums")
    suspend fun getAlbums(@Header("x-api-key") apiKey: String): List<Album>

    @POST("api/search/metadata")
    suspend fun searchAssetsByAlbum(
        @Header("x-api-key") apiKey: String,
        @Body request: AssetSearchRequest
    ): AssetSearchResponse
}