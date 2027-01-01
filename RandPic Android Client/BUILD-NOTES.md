# RandPic – build notes (imgserve edition)

## Verified baseline (December 2026)

| Component | Version | Note |
|-----------|---------|------|
| Compose BOM | **2026.11.01** (Compose 1.13, Material 3 1.5.0) | Needs Kotlin ≥ 2.2 and **compileSdk 37.1** |
| Android Gradle Plugin | ≥ 9.1.1 | Required by the Compose 1.12+ releases; use the version Android Studio recommends |
| Kotlin | ≥ 2.2 (Coil 3.6 is built with 2.4.x) | Use the newest stable your AGP supports |
| Coil | **3.6.3** | Coil 3 uses the `coil3.*` packages (the old code imported Coil 2's `coil.compose`) |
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

    testImplementation("junit:junit:4.13.2")
}
```

**Remove** from the old build: `smbj`, `retrofit` + `converter-gson`, `gson`, `androidx.security:security-crypto`,
`androidx.documentfile`, and the old `io.coil-kt:coil-compose` (Coil 2).

## Manifest

```xml
<uses-permission android:name="android.permission.INTERNET" />

<application
    android:allowBackup="false"
    android:usesCleartextTraffic="false"
    ... >
```
`allowBackup="false"` matters: the server secret is encrypted with a device-bound Keystore key, so a restored
backup could never decrypt it (and the password hash/lockout counters should not travel between devices either).
If you target Android 12+ and have `dataExtractionRules`, exclude everything there too.

## Files to delete

`network/ImmichApi.kt`, `network/SmbHelper.kt`, `data/SecureStorage.kt`, the old `data/Models.kt`,
the old screens (`HomeScreen`, `LoginScreen`, `SetPasswordScreen`, `SettingsScreen`, `PlaylistCreationScreen`,
`SlideshowScreen`, and `LoadingSlideshowScreen`) and the old `MainActivity.kt`. The new files replace them.
`ui/theme/` (`RandPicTheme`) is unchanged and was not part of the upload; the app calls `RandPicTheme(darkTheme = ...)`.

## Tests

`./gradlew testDebugUnitTest` runs `SigningTest` (which pins the request-signing format against the same vector the
Go server tests) and `PasswordHasherTest`.
