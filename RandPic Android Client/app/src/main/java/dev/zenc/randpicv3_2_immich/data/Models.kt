package dev.zenc.randpicv3_2_immich.data

data class Album(
    val id: String,
    val albumName: String?,
    val assetCount: Int?
)

data class Asset(
    val id: String,
    val type: String?
)

data class AssetSearchRequest(
    val albumIds: List<String>,
    val size: Int = 1000,
    val page: Int
)

data class AssetPageResult(
    val total: Int?,
    val count: Int?,
    val items: List<Asset>?
)

data class AssetSearchResponse(
    val assets: AssetPageResult?
)

data class Playlist(
    val id: String,
    val name: String,
    val sourceItems: List<PlaylistSourceItem>
)

data class PlaylistSourceItem(
    val sourceId: String,
    val sourceType: SourceType, // IMMICH, LOCAL, NETWORK
    val displayName: String,
    val startPage: Int = 1,
    val numPages: Int = 1,
    val relativePath: String = ""
)

enum class SourceType {
    IMMICH, LOCAL, NETWORK
}