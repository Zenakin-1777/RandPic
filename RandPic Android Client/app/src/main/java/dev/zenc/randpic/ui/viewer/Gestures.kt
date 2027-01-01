package dev.zenc.randpic.ui.viewer

import dev.zenc.randpic.data.SwipeLength
import kotlin.math.abs

enum class Step { PREVIOUS, NONE, NEXT }

/** What a touch means, given where it happened. Free of UI code so that it can be tested. */
object Gestures {
    /** The left part of the screen that goes back when tapped. */
    private const val PREVIOUS_ZONE = 0.3f

    /** Double-tapping this much of either side of a video jumps; the middle plays and pauses. */
    private const val JUMP_ZONE = 0.35f

    const val JUMP_MS = 10_000L

    /** A horizontal movement has to clearly outweigh the vertical one to be a swipe. */
    private const val DIRECTION_RATIO = 1.5f

    fun tap(x: Float, width: Int): Step = if (x < width * PREVIOUS_ZONE) Step.PREVIOUS else Step.NEXT

    fun swipe(dx: Float, dy: Float, width: Int, length: SwipeLength): Step = when {
        abs(dx) < width * length.fraction || abs(dx) < abs(dy) * DIRECTION_RATIO -> Step.NONE
        dx < 0 -> Step.NEXT
        else -> Step.PREVIOUS
    }

    /** How far a double tap on a video jumps, in milliseconds; 0 means play or pause. */
    fun jump(x: Float, width: Int): Long = when {
        x < width * JUMP_ZONE -> -JUMP_MS
        x > width * (1 - JUMP_ZONE) -> JUMP_MS
        else -> 0L
    }

    /** Whether a touch began where a palm rests or where the system's back gesture starts. */
    fun isAtEdge(x: Float, width: Int, margin: Float): Boolean = x < margin || x > width - margin
}
