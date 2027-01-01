package dev.zenc.randpic.ui.screens

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.pm.ActivityInfo
import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import coil3.compose.AsyncImage
import coil3.compose.AsyncImagePainter
import coil3.request.ImageRequest
import dev.zenc.randpic.R
import dev.zenc.randpic.data.Media
import dev.zenc.randpic.data.SessionItem
import dev.zenc.randpic.data.folderText
import dev.zenc.randpic.session.SlideshowSession
import dev.zenc.randpic.session.SlideshowState
import dev.zenc.randpic.ui.viewer.Gestures
import dev.zenc.randpic.ui.viewer.OverlayButton
import dev.zenc.randpic.ui.viewer.Step
import dev.zenc.randpic.ui.viewer.TouchLock
import dev.zenc.randpic.ui.viewer.VideoControls
import dev.zenc.randpic.ui.viewer.VideoPicture
import kotlinx.coroutines.delay
import java.text.NumberFormat

/**
 * Full-screen viewer for images and videos.
 *
 * On an image, tapping the right side goes to the next item and tapping the left 30% to the previous
 * one; a long press shows or hides the overlay. On a video, a tap shows the controls, a double tap
 * jumps or pauses, and holding speeds it up. Swiping goes to the next or previous item on both.
 * [dev.zenc.randpic.data.ViewerPrefs] can turn each of these off.
 */
@Composable
fun SlideshowScreen(session: SlideshowSession, onExit: () -> Unit) {
    ImmersiveEffect()
    BackHandler(onBack = onExit) // the viewer replaces this with its own, more careful one
    Box(
        Modifier
            .fillMaxSize()
            .background(Color.Black)
            .onSizeChanged { session.updateViewport(it.width, it.height) }
    ) {
        when (val state = session.state) {
            SlideshowState.Loading -> CircularProgressIndicator(Modifier.align(Alignment.Center), color = Color.White)
            is SlideshowState.Failed -> FailureView(state.message, onRetry = session::retry, onExit = onExit)
            SlideshowState.Ready -> Viewer(session, onExit)
        }
    }
}

@Composable
private fun Viewer(session: SlideshowSession, onExit: () -> Unit) {
    val item = session.current
    val video = session.video
    val prefs = session.prefs
    val isVideo = item?.media == Media.VIDEO
    val tapShowsControls = !prefs.navigateBy.taps || (isVideo && !prefs.tapVideoNavigates)

    var chrome by remember { mutableStateOf(true) }
    var touches by remember { mutableIntStateOf(0) } // restarts the countdown that hides the overlay
    var hint by remember { mutableStateOf<String?>(null) }
    var locked by rememberSaveable { mutableStateOf(false) }
    var lockReminder by remember { mutableIntStateOf(0) }
    var lastBack by remember { mutableLongStateOf(0L) }

    val keepChrome = isVideo && !video.playing
    LaunchedEffect(chrome, touches, keepChrome) {
        if (chrome && !keepChrome) {
            delay(if (isVideo) 3500 else 2500)
            chrome = false
        }
    }
    LaunchedEffect(session.notice) {
        if (session.notice != null) {
            delay(3000)
            session.dismissNotice()
        }
    }
    LaunchedEffect(hint) {
        if (hint != null) {
            delay(700)
            hint = null
        }
    }
    BackHandler {
        val now = SystemClock.elapsedRealtime()
        when {
            locked -> lockReminder++
            !prefs.confirmExit || now - lastBack < BACK_AGAIN_MS -> onExit()
            else -> {
                lastBack = now
                session.showNotice("Go back again to leave")
            }
        }
    }

    fun go(step: Step) = when (step) {
        Step.NEXT -> session.next()
        Step.PREVIOUS -> session.previous()
        Step.NONE -> Unit
    }

    Box(Modifier.fillMaxSize()) {
        // The picture and its gestures. Everything drawn after this box lies above it, and keeps
        // touches on buttons from also counting as gestures.
        Box(
            Modifier
                .fillMaxSize()
                .pointerInput(session, isVideo, tapShowsControls) {
                    val margin = EDGE_MARGIN.toPx()
                    fun ignored(at: Offset) = prefs.ignoreEdges && Gestures.isAtEdge(at.x, size.width, margin)
                    detectTapGestures(
                        onPress = {
                            tryAwaitRelease()
                            video.holdFast(false)
                        },
                        onTap = { at ->
                            when {
                                ignored(at) -> Unit
                                tapShowsControls -> chrome = !chrome
                                else -> go(Gestures.tap(at.x, size.width))
                            }
                        },
                        // Only where it is needed: waiting for a second tap delays the first one.
                        onDoubleTap = if (!isVideo || !tapShowsControls) null else { at ->
                            val jump = Gestures.jump(at.x, size.width)
                            if (jump == 0L) {
                                video.togglePlaying()
                            } else {
                                video.seekBy(jump)
                                hint = if (jump > 0) "+10 s" else "−10 s"
                            }
                        },
                        onLongPress = {
                            if (isVideo && prefs.holdToSpeedUp && video.playing) video.holdFast(true) else chrome = !chrome
                        }
                    )
                }
                .pointerInput(session) {
                    val margin = EDGE_MARGIN.toPx()
                    var active = false
                    var moved = Offset.Zero
                    detectDragGestures(
                        onDragStart = { at ->
                            moved = Offset.Zero
                            active = prefs.navigateBy.swipes &&
                                !(prefs.ignoreEdges && Gestures.isAtEdge(at.x, size.width, margin))
                        },
                        onDragEnd = {
                            if (active) go(Gestures.swipe(moved.x, moved.y, size.width, prefs.swipeLength))
                        }
                    ) { change, amount ->
                        change.consume()
                        moved += amount
                    }
                }
        ) {
            when (item?.media) {
                null -> CircularProgressIndicator(Modifier.align(Alignment.Center), color = Color.White)
                Media.IMAGE -> ImagePicture(session, item)
                Media.VIDEO -> VideoPicture(video, Modifier.fillMaxSize())
            }
        }

        AnimatedVisibility(
            visible = chrome && !locked,
            enter = fadeIn(),
            exit = fadeOut(),
            modifier = Modifier.align(Alignment.TopCenter).fillMaxWidth().safeDrawingPadding()
        ) {
            TopButtons(isVideo, onLock = { locked = true }, onExit = onExit)
        }

        val pill = if (video.fast) "2×" else hint
        if (pill != null) Pill(pill, Modifier.align(Alignment.TopCenter).safeDrawingPadding().padding(top = 64.dp))

        Column(
            Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            AnimatedVisibility(visible = session.notice != null, enter = fadeIn(), exit = fadeOut()) {
                Pill(session.notice ?: "")
            }
            AnimatedVisibility(visible = chrome && !locked, enter = fadeIn(), exit = fadeOut()) {
                val fmt = remember { NumberFormat.getIntegerInstance() }
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (item != null) Pill(folderText(item.folder))
                    Pill("${fmt.format(session.position + 1)} / ${fmt.format(session.total)}")
                    if (isVideo && video.error == null) VideoControls(video, onTouched = { touches++ })
                }
            }
        }

        if (locked) {
            TouchLock(reminder = lockReminder, onUnlock = {
                locked = false
                chrome = true
            })
        }
    }
}

@Composable
private fun BoxScope.ImagePicture(session: SlideshowSession, item: SessionItem) {
    val context = LocalContext.current
    var imageState by remember(item.url) { mutableStateOf<AsyncImagePainter.State?>(null) }
    var spinnerAllowed by remember(item.url) { mutableStateOf(false) }
    LaunchedEffect(item.url) {
        delay(350) // avoid a flash of spinner when the image is already cached
        spinnerAllowed = true
    }

    AsyncImage(
        model = ImageRequest.Builder(context).data(session.absoluteUrl(item)).build(),
        contentDescription = null,
        imageLoader = session.imageLoader,
        contentScale = ContentScale.Fit,
        onState = { imageState = it },
        modifier = Modifier.fillMaxSize()
    )
    val state = imageState
    if (state is AsyncImagePainter.State.Loading && spinnerAllowed) {
        CircularProgressIndicator(Modifier.align(Alignment.Center), color = Color.White)
    }
    if (state is AsyncImagePainter.State.Error) {
        Text(
            "This image couldn't be loaded.\nGo on to the next one.",
            color = Color.White,
            textAlign = TextAlign.Center,
            modifier = Modifier.align(Alignment.Center).padding(32.dp)
        )
    }
}

@Composable
private fun TopButtons(isVideo: Boolean, onLock: () -> Unit, onExit: () -> Unit) {
    val activity = LocalView.current.context.findActivity()
    Row(Modifier.fillMaxWidth().padding(8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OverlayButton(onClick = onExit) {
            Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back to playlists", tint = Color.White)
        }
        Spacer(Modifier.weight(1f))
        if (isVideo && activity != null) {
            OverlayButton(onClick = {
                val turned = activity.requestedOrientation == ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                activity.requestedOrientation =
                    if (turned) ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED else ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            }) { Icon(painterResource(R.drawable.ic_rotate), contentDescription = "Turn the screen", tint = Color.White) }
        }
        OverlayButton(onClick = onLock) {
            Icon(Icons.Default.Lock, contentDescription = "Ignore touches until unlocked", tint = Color.White)
        }
    }
}

@Composable
private fun Pill(text: String, modifier: Modifier = Modifier) {
    Text(
        text,
        color = Color.White,
        style = MaterialTheme.typography.labelLarge,
        modifier = modifier
            .clip(RoundedCornerShape(50))
            .background(Color.Black.copy(alpha = 0.6f))
            .padding(horizontal = 14.dp, vertical = 7.dp)
    )
}

@Composable
private fun FailureView(message: String, onRetry: () -> Unit, onExit: () -> Unit) {
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center
    ) {
        Text(message, color = Color.White, textAlign = TextAlign.Center)
        Spacer(Modifier.padding(8.dp))
        OutlinedButton(onClick = onRetry) { Text("Try again", color = Color.White) }
        OutlinedButton(onClick = onExit) { Text("Back", color = Color.White) }
    }
}

/** Hides the system bars and keeps the screen on while the slideshow is visible, and undoes any turning. */
@Composable
private fun ImmersiveEffect() {
    val view = LocalView.current
    DisposableEffect(view) {
        val window = view.context.findActivity()?.window
        val controller = window?.let { WindowCompat.getInsetsController(it, view) }
        controller?.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller?.hide(WindowInsetsCompat.Type.systemBars())
        view.keepScreenOn = true
        onDispose {
            controller?.show(WindowInsetsCompat.Type.systemBars())
            view.keepScreenOn = false
            view.context.findActivity()?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
    }
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}

private val EDGE_MARGIN = 28.dp
private const val BACK_AGAIN_MS = 2500L
