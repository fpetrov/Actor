# Android release

The Android client opens the same `FordFlatVillage` scene as the desktop client. Its package ID is `com.actor.ford.flat`. The APK targets ARM64 phones with Android 8.0 (API 26) or later and OpenGL ES 3.1 graphics support. Vulkan is used when available.

On macOS, use the project's Unity 6000.6.4f1 with Android Build Support, JDK 17, SDK Platform 36, Build Tools 36.0.0, Android command-line tools and platform tools, NDK 27.2.12479018, and the Android SDK's CMake 3.22.1. These tools can be shared with other projects. Unity looks for its JDK, SDK and NDK at `PlaybackEngines/AndroidPlayer/{OpenJDK,SDK,NDK}` in the editor installation. Python 3 and Pillow generate the launcher icon and repack the tall watermill sheets.

From the repository root run

```sh
python3 scripts/ford-android/build.py
```

The script copies the project to a temporary APFS directory and builds a non-development IL2CPP player. To reuse Unity's import cache, supply `--work "/path/to/an/empty/directory"` on the first build, then reuse that path. The renderer, desktop scenes and editor project stay in the original checkout.

The output is `build/ford-android-release/bell-at-the-ford-android.apk`. The script verifies the APK signature, alignment, package, API levels and native ABI before replacing the previous output. The Unity build log is written next to the APK.

On first release the script creates an encrypted PKCS12 keystore and its random password in `~/.local/share/ford-release/`, with owner-only access. Back up both `android-release.p12` and `android-release.pass` privately. Future releases of an installed package must use that same identity. If moving to another build machine, restore the pair before running the script. Publish only the signed APK.

For a new Android release, set `PlayerSettings.bundleVersion` to the release version and increase `PlayerSettings.Android.bundleVersionCode` in `FordAndroidRelease.cs`.
