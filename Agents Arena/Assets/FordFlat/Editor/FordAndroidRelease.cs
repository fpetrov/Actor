#if UNITY_EDITOR && UNITY_ANDROID
using System.IO;
using UnityEditor;
using UnityEditor.Android;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEngine;
using UnityEngine.Experimental.Rendering;
using UnityEngine.Rendering;

namespace Actor.Presentation.FordFlat.Editor
{
    internal static class FordAndroidRelease
    {
        // This entry point is run in the disposable project made by scripts/ford-android/build.py.
        public static void Build()
        {
            string project = Path.GetDirectoryName(Application.dataPath);
            if (!Application.isBatchMode || !File.Exists(Path.Combine(project, ".ford-android-build")))
                throw new BuildFailedException("Use scripts/ford-android/build.py to build in an isolated Android project.");

            var android = NamedBuildTarget.Android;
            PlayerSettings.SetApplicationIdentifier(android, "com.actor.ford.flat");
            PlayerSettings.productName = FordRelease.Product;
            PlayerSettings.bundleVersion = FordRelease.VersionName;
            PlayerSettings.Android.bundleVersionCode = 6;
            PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel26;
            PlayerSettings.Android.targetSdkVersion = (AndroidSdkVersions)36;
            PlayerSettings.SetScriptingBackend(android, ScriptingImplementation.IL2CPP);
            PlayerSettings.SetManagedStrippingLevel(android, ManagedStrippingLevel.Minimal);
            PlayerSettings.Android.targetArchitectures = AndroidArchitecture.ARM64;
            PlayerSettings.Android.forceInternetPermission = true;
            PlayerSettings.Android.forceSDCardPermission = false;
            PlayerSettings.Android.optimizedFramePacing = true;
            PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.Android, false);
            PlayerSettings.SetGraphicsAPIs(BuildTarget.Android, new[] { GraphicsDeviceType.Vulkan, GraphicsDeviceType.OpenGLES3 });
            PlayerSettings.insecureHttpOption = InsecureHttpOption.NotAllowed;
            PlayerSettings.defaultInterfaceOrientation = UIOrientation.AutoRotation;
            PlayerSettings.allowedAutorotateToPortrait = false;
            PlayerSettings.allowedAutorotateToPortraitUpsideDown = false;
            PlayerSettings.allowedAutorotateToLandscapeLeft = true;
            PlayerSettings.allowedAutorotateToLandscapeRight = true;
            PlayerSettings.Android.useCustomKeystore = false;
            EditorUserBuildSettings.buildAppBundle = false;
            EditorUserBuildSettings.exportAsGoogleAndroidProject = false;
            SetBellIcon(android);
            PrepareWorldAtlases();

            string output = Path.Combine(project, "ford-unsigned.apk");
            var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
            {
                scenes = new[] { FordFlatBuild.Scene }, locationPathName = output,
                target = BuildTarget.Android, options = BuildOptions.CompressWithLz4HC
            });
            if (report.summary.result != BuildResult.Succeeded)
                throw new BuildFailedException("Android player build failed. See the Unity build log.");
            Debug.Log("FORD_ANDROID_PLAYER " + output);
        }

        private static void PrepareWorldAtlases()
        {
            const string root = "Assets/FordFlat/Resources/FordFlat/";
            var atlases = AssetDatabase.FindAssets("t:Texture2D", new[] { root + "Buildings", root + "Objects", root + "Creatures" });
            AssetDatabase.StartAssetEditing();
            try
            {
                foreach (var guid in atlases)
                {
                    var path = AssetDatabase.GUIDToAssetPath(guid);
                    var importer = (TextureImporter)AssetImporter.GetAtPath(path);
                    if (!importer.isReadable) continue;
                    importer.isReadable = false;
                    importer.SaveAndReimport();
                }
            }
            finally { AssetDatabase.StopAssetEditing(); }

            foreach (var guid in atlases)
            {
                var path = AssetDatabase.GUIDToAssetPath(guid);
                var importer = (TextureImporter)AssetImporter.GetAtPath(path);
                importer.GetSourceTextureWidthAndHeight(out int width, out int height);
                var atlas = AssetDatabase.LoadAssetAtPath<Texture2D>(path);
                if (atlas.width != width || atlas.height != height || atlas.isReadable)
                    throw new BuildFailedException($"Android import changed the size or kept a CPU copy of {path}: {atlas.width}×{atlas.height}, source {width}×{height}.");
                if (Mathf.Max(width, height) > 4096 || atlas.mipmapCount != 1 ||
                    atlas.filterMode != FilterMode.Point || GraphicsFormatUtility.IsCompressedFormat(atlas.graphicsFormat))
                    throw new BuildFailedException($"Android import did not preserve the pixel art and masks of {path}.");
            }
            Debug.Log($"FORD_ANDROID_ATLASES validated native pixel dimensions and GPU-only storage for {atlases.Length} atlases.");
        }

        private static void SetBellIcon(NamedBuildTarget target)
        {
            const string icons = "Assets/Editor/FordAndroidIcons/";
            var icon = AssetDatabase.LoadAssetAtPath<Texture2D>(icons + "bell.png");
            var backplate = AssetDatabase.LoadAssetAtPath<Texture2D>(icons + "backplate.png");
            var glyph = AssetDatabase.LoadAssetAtPath<Texture2D>(icons + "glyph.png");
            if (!icon || !backplate || !glyph) throw new BuildFailedException("Missing release launcher artwork.");
            foreach (var kind in PlayerSettings.GetSupportedIconKindsForPlatform(BuildTargetGroup.Android))
            {
                var slots = PlayerSettings.GetPlatformIcons(target, kind);
                foreach (var slot in slots)
                {
                    if (slot.minLayerCount > 1)
                    {
                        slot.SetTexture(backplate, 0);
                        slot.SetTexture(glyph, 1);
                    }
                    else slot.SetTexture(icon, 0);
                }
                PlayerSettings.SetPlatformIcons(target, kind, slots);
            }
        }
    }

    // Unity emits its own legacy fallback when targeting API 26+ with adaptive icons.
    // Some launchers and file managers still display that density-specific PNG.
    internal sealed class FordAndroidLauncherArt : IPostGenerateGradleAndroidProject
    {
        public int callbackOrder => 100;

        public void OnPostGenerateGradleAndroidProject(string unityLibrary)
        {
            if (!File.Exists(Path.Combine(Application.dataPath, "../.ford-android-build"))) return;
            string res = Path.Combine(Path.GetDirectoryName(unityLibrary), "launcher/src/main/res");
            string legacy = Path.Combine(Application.dataPath, "Editor/FordAndroidIcons/legacy");
            foreach (string art in Directory.GetFiles(legacy, "*.png"))
            {
                string target = Path.Combine(res, "mipmap-" + Path.GetFileNameWithoutExtension(art));
                Directory.CreateDirectory(target);
                File.Copy(art, Path.Combine(target, "app_icon.png"), true);
            }
        }
    }
}
#endif
