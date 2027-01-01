package dev.zenc.randpic

import dev.zenc.randpic.data.SwipeLength
import dev.zenc.randpic.ui.viewer.Gestures
import dev.zenc.randpic.ui.viewer.Step
import dev.zenc.randpic.ui.viewer.formatSpeed
import dev.zenc.randpic.ui.viewer.formatTime
import dev.zenc.randpic.video.PlaybackErrors
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GesturesTest {
    private val width = 1000

    @Test
    fun tapsOnTheLeftGoBack() {
        assertEquals(Step.PREVIOUS, Gestures.tap(100f, width))
        assertEquals(Step.NEXT, Gestures.tap(301f, width))
    }

    @Test
    fun swipesFollowTheFinger() {
        assertEquals(Step.NEXT, Gestures.swipe(-400f, 0f, width, SwipeLength.MEDIUM))
        assertEquals(Step.PREVIOUS, Gestures.swipe(400f, 0f, width, SwipeLength.MEDIUM))
    }

    @Test
    fun shortOrSlantedMovementsAreNotSwipes() {
        assertEquals(Step.NONE, Gestures.swipe(-159f, 0f, width, SwipeLength.MEDIUM))
        assertEquals(Step.NONE, Gestures.swipe(-300f, 250f, width, SwipeLength.MEDIUM))
        assertEquals(Step.NEXT, Gestures.swipe(-100f, 0f, width, SwipeLength.SHORT))
        assertEquals(Step.NONE, Gestures.swipe(-300f, 0f, width, SwipeLength.LONG))
    }

    @Test
    fun doubleTapsJumpAtTheSidesAndPauseInTheMiddle() {
        assertEquals(-10_000L, Gestures.jump(100f, width))
        assertEquals(0L, Gestures.jump(500f, width))
        assertEquals(10_000L, Gestures.jump(900f, width))
    }

    @Test
    fun edges() {
        assertTrue(Gestures.isAtEdge(10f, width, 60f))
        assertTrue(Gestures.isAtEdge(970f, width, 60f))
        assertFalse(Gestures.isAtEdge(500f, width, 60f))
    }
}

class FormatsTest {
    @Test
    fun times() {
        assertEquals("0:00", formatTime(-5))
        assertEquals("0:07", formatTime(7_900))
        assertEquals("12:30", formatTime(750_000))
        assertEquals("1:02:03", formatTime(3_723_000))
    }

    @Test
    fun speeds() {
        assertEquals("1×", formatSpeed(1f))
        assertEquals("1.25×", formatSpeed(1.25f))
        assertEquals("0.5×", formatSpeed(0.5f))
    }
}

class PlaybackErrorsTest {
    @Test
    fun theHttpStatusSaysMoreThanThePlayer() {
        assertTrue("no longer" in PlaybackErrors.describe(2004, 404))
        assertTrue("503" in PlaybackErrors.describe(2004, 503))
        assertTrue("connection" in PlaybackErrors.describe(2001, null))
        assertTrue("damaged" in PlaybackErrors.describe(3003, null))
        assertEquals(PlaybackErrors.UNSUPPORTED, PlaybackErrors.describe(4003, null))
    }
}
