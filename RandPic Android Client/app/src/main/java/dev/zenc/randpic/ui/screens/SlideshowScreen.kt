package dev.zenc.randpic.ui.screens

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import coil3.compose.AsyncImage
import coil3.compose.AsyncImagePainter
import coil3.request.ImageRequest
import dev.zenc.randpic.session.SlideshowSession
import dev.zenc.randpic.session.SlideshowState
import kotlinx.coroutines.delay
import java.text.NumberFormat

/**
 * Full-screen viewer. Tap the right side (or swipe left) for the next image, the left
 * 30% (or swipe right) for the previous one. Long-press toggles the overlay.
 */
@Composable
fun SlideshowScreen(session: SlideshowSession, onExit: () -> Unit) {
    ImmersiveEffect()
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
    val context = LocalContext.current
    val item = session.current
    var chrome by remember { mutableStateOf(true) }

    LaunchedEffect(chrome) {
        if (chrome) {
            delay(2500)
            chrome = false
        }
    }
    LaunchedEffect(session.notice) {
        if (session.notice != null) {
            delay(3000)
            session.dismissNotice()
        }
    }

    Box(
        Modifier
            .fillMaxSize()
            .pointerInput(session) {
                detectTapGestures(
                    onTap = { offset -> if (offset.x < size.width * 0.3f) session.previous() else session.next() },
                    onLongPress = { chrome = !chrome }
                )
            }
            .pointerInput(session) {
                var dragged = 0f
                detectHorizontalDragGestures(
                    onDragStart = { dragged = 0f },
                    onHorizontalDrag = { change, amount ->
                        change.consume()
                        dragged += amount
                    },
                    onDragEnd = {
                        if (dragged < -SWIPE_THRESHOLD) session.next() else if (dragged > SWIPE_THRESHOLD) session.previous()
                    }
                )
            }
    ) {
        if (item == null) {
            CircularProgressIndicator(Modifier.align(Alignment.Center), color = Color.White)
        } else {
            var imageState by remember(item.url) { mutableStateOf<AsyncImagePainter.State?>(null) }
            var spinnerAllowed by remember(item.url) { mutableStateOf(false) }
            LaunchedEffect(item.url) {
                delay(350) // avoid a flash of spinner when the image is already cached
                spinnerAllowed = true
            }

            AsyncImage(
                model = ImageRequest.Builder(context).data(session.imageUrl(item)).build(),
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
                    "This image couldn't be loaded.\nTap to continue.",
                    color = Color.White,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.align(Alignment.Center).padding(32.dp)
                )
            }
        }

        AnimatedVisibility(
            visible = chrome,
            enter = fadeIn(),
            exit = fadeOut(),
            modifier = Modifier.align(Alignment.TopStart).safeDrawingPadding()
        ) {
            IconButton(
                onClick = onExit,
                modifier = Modifier.padding(8.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.55f))
            ) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back", tint = Color.White) }
        }

        Column(
            Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            AnimatedVisibility(visible = session.notice != null, enter = fadeIn(), exit = fadeOut()) {
                Text(
                    session.notice ?: "",
                    color = Color.White,
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.65f)).padding(horizontal = 14.dp, vertical = 8.dp)
                )
            }
            AnimatedVisibility(visible = chrome, enter = fadeIn(), exit = fadeOut()) {
                val fmt = remember { NumberFormat.getIntegerInstance() }
                Text(
                    "${fmt.format(session.position + 1)} / ${fmt.format(session.total)}",
                    color = Color.White,
                    style = MaterialTheme.typography.labelLarge,
                    modifier = Modifier.padding(top = 8.dp).clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.55f)).padding(horizontal = 12.dp, vertical = 6.dp)
                )
            }
        }
    }
}

@Composable
private fun FailureView(message: String, onRetry: () -> Unit, onExit: () -> Unit) {
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = androidx.compose.foundation.layout.Arrangement.Center
    ) {
        Text(message, color = Color.White, textAlign = TextAlign.Center)
        androidx.compose.foundation.layout.Spacer(Modifier.padding(8.dp))
        OutlinedButton(onClick = onRetry) { Text("Try again", color = Color.White) }
        OutlinedButton(onClick = onExit) { Text("Back", color = Color.White) }
    }
}

/** Hides the system bars and keeps the screen on while the slideshow is visible. */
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
        }
    }
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}

private const val SWIPE_THRESHOLD = 120f
