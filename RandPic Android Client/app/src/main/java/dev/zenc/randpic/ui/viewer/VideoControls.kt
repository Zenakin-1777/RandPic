package dev.zenc.randpic.ui.viewer

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.ui.compose.ContentFrame
import dev.zenc.randpic.R
import dev.zenc.randpic.video.VideoPlayback
import kotlinx.coroutines.delay

/** The picture of the current video, plus whatever has to be said about it. */
@OptIn(UnstableApi::class)
@Composable
fun VideoPicture(video: VideoPlayback, modifier: Modifier = Modifier) {
    var spinnerAllowed by remember { mutableStateOf(false) }
    LaunchedEffect(video.buffering) {
        spinnerAllowed = false
        if (video.buffering) {
            delay(350) // most jumps are over before a spinner would help
            spinnerAllowed = true
        }
    }
    Box(modifier, contentAlignment = Alignment.Center) {
        ContentFrame(player = video.player)
        val error = video.error
        when {
            error != null -> Column(Modifier.padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(error, color = Color.White, textAlign = TextAlign.Center)
                OutlinedButton(onClick = video::retry, modifier = Modifier.padding(top = 16.dp)) {
                    Text("Try again", color = Color.White)
                }
            }
            video.buffering && spinnerAllowed -> CircularProgressIndicator(color = Color.White)
            // Also what a video looks like if it doesn't start by itself.
            !video.playing && !video.buffering -> OverlayButton(
                onClick = video::togglePlaying,
                modifier = Modifier.size(72.dp)
            ) { Icon(Icons.Default.PlayArrow, contentDescription = "Play", tint = Color.White, modifier = Modifier.size(40.dp)) }
        }
    }
}

/** Seek bar and buttons. [onTouched] is called on every use, so the caller can keep them visible. */
@Composable
fun VideoControls(video: VideoPlayback, onTouched: () -> Unit, modifier: Modifier = Modifier) {
    fun use(action: () -> Unit): () -> Unit = {
        onTouched()
        action()
    }
    Column(
        modifier
            .widthIn(max = 640.dp)
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .background(Color.Black.copy(alpha = 0.6f))
            .padding(horizontal = 14.dp, vertical = 6.dp)
    ) {
        SeekBar(video, onTouched)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            PlainButton(
                icon = if (video.muted) R.drawable.ic_sound_off else R.drawable.ic_sound_on,
                description = if (video.muted) "Turn sound on" else "Turn sound off",
                onClick = use { video.mute(!video.muted) }
            )
            PlainButton(R.drawable.ic_back_10, "Back 10 seconds", use { video.seekBy(-Gestures.JUMP_MS) })
            IconButton(onClick = use(video::togglePlaying)) {
                if (video.playing) {
                    Icon(painterResource(R.drawable.ic_pause), contentDescription = "Pause", tint = Color.White)
                } else {
                    Icon(Icons.Default.PlayArrow, contentDescription = "Play", tint = Color.White)
                }
            }
            PlainButton(R.drawable.ic_forward_10, "Forward 10 seconds", use { video.seekBy(Gestures.JUMP_MS) })
            TextButton(
                onClick = use(video::nextSpeed),
                modifier = Modifier.semantics { contentDescription = "Speed ${video.speed} times. Tap to change." }
            ) { Text(formatSpeed(video.speed), color = Color.White) }
        }
    }
}

@Composable
private fun SeekBar(video: VideoPlayback, onTouched: () -> Unit) {
    var dragging by remember { mutableStateOf(false) }
    var target by remember { mutableFloatStateOf(0f) }
    val duration = video.durationMs
    val position = if (dragging) target.toLong() else video.positionMs
    Row(verticalAlignment = Alignment.CenterVertically) {
        TimeLabel(position)
        Slider(
            value = position.toFloat().coerceIn(0f, duration.toFloat().coerceAtLeast(1f)),
            onValueChange = {
                dragging = true
                target = it
                onTouched()
            },
            onValueChangeFinished = {
                video.seekTo(target.toLong())
                dragging = false
            },
            valueRange = 0f..duration.toFloat().coerceAtLeast(1f),
            enabled = duration > 0,
            colors = SliderDefaults.colors(inactiveTrackColor = Color.White.copy(alpha = 0.3f)),
            modifier = Modifier.weight(1f).padding(horizontal = 10.dp).semantics { contentDescription = "Position in the video" }
        )
        TimeLabel(duration)
    }
}

@Composable
private fun TimeLabel(milliseconds: Long) {
    Text(formatTime(milliseconds), color = Color.White, style = MaterialTheme.typography.labelMedium)
}

@Composable
private fun PlainButton(@DrawableRes icon: Int, description: String, onClick: () -> Unit) {
    IconButton(onClick = onClick) { Icon(painterResource(icon), contentDescription = description, tint = Color.White) }
}

/** A round, translucent button that stays readable on any picture. */
@Composable
fun OverlayButton(onClick: () -> Unit, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    IconButton(
        onClick = onClick,
        modifier = modifier.clip(CircleShape).background(Color.Black.copy(alpha = 0.55f)),
        content = content
    )
}
