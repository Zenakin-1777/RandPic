package dev.zenc.randpic.ui.viewer

/** "0:07", "12:30" or "1:02:03". */
fun formatTime(milliseconds: Long): String {
    val seconds = milliseconds.coerceAtLeast(0L) / 1000
    val (h, m, s) = Triple(seconds / 3600, seconds / 60 % 60, seconds % 60)
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
}

/** "1×" or "1.25×". */
fun formatSpeed(speed: Float): String = speed.toString().removeSuffix(".0") + "×"
