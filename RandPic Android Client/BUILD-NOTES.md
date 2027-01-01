# RandPic – build notes (imgserve edition)

## Verified baseline (December 2026)

| Component | Version | Note |
|-----------|---------|------|
| Compose BOM | **2026.11.01** (Compose 1.13, Material 3 1.5.0) | Needs Kotlin ≥ 2.2 and **compileSdk 37.1** |
| Android Gradle Plugin | ≥ 9.1.1 | Required by the Compose 1.12+ releases; use the version Android Studio recommends |
| Kotlin | ≥ 2.2 (Coil 3.6 is built with 2.4.x) | Use the newest stable your AGP supports |
| Coil | **3.6.3** | Coil 3 uses the `coil3.*` packages (the old code imported Coil 2's `coil.compose`) |
| Media3 (ExoPlayer) | **1.11.2** | Plays videos; needs minSdk 23 or higher. Built against OkHttp 4.12, checked against 5.5.1 |
| OkHttp | **5.x** (5.5.1 confirmed to exist; take the newest 5.x) | Code uses OkHttp 5's non-null `response.body` |
| `androidx.security:security-crypto` | **removed** | Deprecated in 2025; replaced by direct Android Keystore use (`SecretVault`) |
| minSdk | **26** recommended | PBKDF2WithHmacSHA256 needs API 26 |

Not pinned here (use the latest stable in your catalog): `androidx.core:core-ktx`, `androidx.activity:activity-compose`,
`androidx.lifecycle:lifecycle-viewmodel-compose`, `androidx.lifecycle:lifecycle-runtime-compose`, `kotlinx-coroutines-android`.

> Coil 3.6.3's *tested* OkHttp line was not confirmed. Keep exactly one OkHttp version in the build. If you see a
> `NoSuchMethodError` from okhttp3 at runtime, pin `okhttp` to 4.12.0 and change one line in
> `ImgServeClient` (`r.body.string()` → `r.body!!.string()`).

## Dependencies (module `app`)

```kotlin
dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.11.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")   // Icons.Default.* used by the screens

    implementation("androidx.core:core-ktx:<latest>")
    implementation("androidx.activity:activity-compose:<latest>")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:<latest>")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:<latest>")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:<latest>")

    implementation("com.squareup.okhttp3:okhttp:5.5.1")               // or newer 5.x
    implementation("io.coil-kt.coil3:coil-compose:3.6.3")
    implementation("io.coil-kt.coil3:coil-network-okhttp:3.6.3")

    implementation("androidx.media3:media3-exoplayer:1.11.2")
    implementation("androidx.media3:media3-datasource-okhttp:1.11.2")   // streams through the signed client
    implementation("androidx.media3:media3-ui-compose:1.11.2")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250517")                        // Android's is a stub in local tests
}
```

If you still have the pre-imgserve version, **remove** from its build: `smbj`, `retrofit` + `converter-gson`, `gson`, `androidx.security:security-crypto`,
`androidx.documentfile`, and the old `io.coil-kt:coil-compose` (Coil 2).

## Manifest

```xml
<uses-permission android:name="android.permission.INTERNET" />
<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />   <!-- load videos ahead on Wi-Fi only -->

<application
    android:allowBackup="false"
    android:usesCleartextTraffic="false"
    ... >
```
`allowBackup="false"` matters: the server secret is encrypted with a device-bound Keystore key, so a restored
backup could never decrypt it (and the password hash/lockout counters should not travel between devices either).
If you target Android 12+ and have `dataExtractionRules`, exclude everything there too.

The activity handles orientation changes itself (`configChanges`), so turning the phone doesn't rebuild the
picture of a running video.

## How videos fit in

```
SlideshowSession ── walks the server's list; decides what is shown and what is loaded ahead
 ├─ Coil ImageLoader          images: whole files, decoded ahead
 └─ VideoPlayback             videos: one ExoPlayer, reused for every video, released with the session
     ├─ VideoCache            what was streamed, up to 1 GB, least recently used dropped first
     └─ VideoPreloader        the first 4 MB of the next two videos
 all through ImgServeClient.http, whose network interceptor signs every request
```

- A player sends several range requests per video. Because signing is a *network* interceptor, each gets its own
  nonce, including the ones OkHttp or ExoPlayer repeat by themselves. Nothing about videos is unsigned.
- `VideoPlayback` belongs to the session, not to a screen. It pauses when the app goes to the background and is
  released when the app locks.
- A silent video doesn't request audio focus, so music from another app keeps playing.
- `network/Wire.kt`, `ui/viewer/Gestures.kt`, `ui/viewer/Formats.kt` and `video/PlaybackErrors.kt` hold the logic
  that needs no Android, which is what the unit tests cover.

## Tests

`./gradlew testDebugUnitTest` runs `SigningTest` (which pins the request-signing format against the same vector the
Go server tests), `PasswordHasherTest`, and the tests in `ModelsTest.kt` and `ViewerTest.kt` for playlists, the server's
JSON, settings, gestures and error messages.

## App icon

`res/mipmap-anydpi/ic_launcher*.xml` combine `drawable/ic_launcher_background`, `_foreground` and `_monochrome`
(themed icons, Android 13 and later). The shapes are those of the Linux app's `packaging/randpic.svg`, scaled to stay
within the 66 dp that no launcher cuts off. The `.webp` files in the other `mipmap` folders show the same picture;
with minSdk 26 only tools use them. If the old icon stays on the home screen after an update, the launcher has cached
it: restart the phone or place the icon again.
