package dev.zenc.randpic.data

import org.json.JSONException
import org.json.JSONObject

/** Which gestures go to the next and previous item. */
enum class NavigateBy(val taps: Boolean, val swipes: Boolean) {
    TAP_AND_SWIPE(taps = true, swipes = true),
    SWIPE(taps = false, swipes = true),
    TAP(taps = true, swipes = false)
}

/** How far a finger has to travel before it counts as a swipe, as a part of the screen's width. */
enum class SwipeLength(val fraction: Float) { SHORT(0.08f), MEDIUM(0.16f), LONG(0.32f) }

enum class VideoEnd { LOOP, NEXT, STOP }

/**
 * How the viewer behaves. The defaults lean towards preventing accidents: videos start silent,
 * touches at the very edge are left to the system, and leaving takes two back gestures.
 */
data class ViewerPrefs(
    val navigateBy: NavigateBy = NavigateBy.TAP_AND_SWIPE,
    val swipeLength: SwipeLength = SwipeLength.MEDIUM,
    val ignoreEdges: Boolean = true,
    val confirmExit: Boolean = true,
    val videoAutoplay: Boolean = true,
    val videoMuted: Boolean = true,
    val videoEnd: VideoEnd = VideoEnd.LOOP,
    /** Taps on a video go to the next or previous item, as on an image, instead of showing the controls. */
    val tapVideoNavigates: Boolean = false,
    val holdToSpeedUp: Boolean = true,
    /** Load the start of upcoming videos on mobile data too, not just on Wi-Fi. */
    val preloadOnMobileData: Boolean = false
) {
    fun toJson(): String = JSONObject()
        .put("navigateBy", navigateBy.name)
        .put("swipeLength", swipeLength.name)
        .put("ignoreEdges", ignoreEdges)
        .put("confirmExit", confirmExit)
        .put("videoAutoplay", videoAutoplay)
        .put("videoMuted", videoMuted)
        .put("videoEnd", videoEnd.name)
        .put("tapVideoNavigates", tapVideoNavigates)
        .put("holdToSpeedUp", holdToSpeedUp)
        .put("preloadOnMobileData", preloadOnMobileData)
        .toString()

    companion object {
        /** Missing or unknown values fall back to their defaults, so old and new versions can read each other's. */
        fun fromJson(text: String?): ViewerPrefs {
            val o = try {
                JSONObject(text ?: return ViewerPrefs())
            } catch (e: JSONException) {
                return ViewerPrefs()
            }
            val d = ViewerPrefs()
            return ViewerPrefs(
                navigateBy = o.enum("navigateBy", d.navigateBy),
                swipeLength = o.enum("swipeLength", d.swipeLength),
                ignoreEdges = o.optBoolean("ignoreEdges", d.ignoreEdges),
                confirmExit = o.optBoolean("confirmExit", d.confirmExit),
                videoAutoplay = o.optBoolean("videoAutoplay", d.videoAutoplay),
                videoMuted = o.optBoolean("videoMuted", d.videoMuted),
                videoEnd = o.enum("videoEnd", d.videoEnd),
                tapVideoNavigates = o.optBoolean("tapVideoNavigates", d.tapVideoNavigates),
                holdToSpeedUp = o.optBoolean("holdToSpeedUp", d.holdToSpeedUp),
                preloadOnMobileData = o.optBoolean("preloadOnMobileData", d.preloadOnMobileData)
            )
        }

        private inline fun <reified T : Enum<T>> JSONObject.enum(key: String, default: T): T {
            val name = optString(key)
            return enumValues<T>().firstOrNull { it.name == name } ?: default
        }
    }
}
