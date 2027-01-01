package dev.zenc.randpic.video

/** What to tell the user when a video doesn't play. */
object PlaybackErrors {
    const val UNSUPPORTED = "This phone can't play this video's format."

    /** Explains an error, given the player's error code and the HTTP status if there was one. */
    fun describe(errorCode: Int, status: Int?): String = when {
        status == 404 -> "This video is no longer on the server."
        status != null -> "The server couldn't send this video (error $status)."
        // Media3 numbers its errors by area: 2xxx input and output, 3xxx parsing, 4xxx decoding.
        errorCode in 2000..2999 -> "The connection to the server was lost."
        errorCode in 3000..3999 -> "This file is damaged, or not a video this phone can open."
        errorCode in 4000..4999 -> UNSUPPORTED
        else -> "This video couldn't be played."
    }
}
