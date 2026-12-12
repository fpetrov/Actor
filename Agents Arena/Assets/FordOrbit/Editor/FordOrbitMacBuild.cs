using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEngine;

namespace Actor.Presentation.FordOrbit.Editor
{
    public static class FordOrbitMacBuild
    {
        const string Scene = "Assets/FordOrbit/Scenes/FordOrbitVillage.unity";

        [MenuItem("ACTOR/Vigil/Build orbit village for macOS")]
        public static void Build()
        {
            BuildScene(Scene, "Ford Painted Village", "com.actor.fordorbit.painted", "-fordOrbitPlayer", "../build/ford-cels");
        }

        internal static void BuildScene(string scene, string productName, string bundleId, string argument, string folder,
            BuildTarget platform = BuildTarget.StandaloneOSX)
        {
            var args = Environment.GetCommandLineArgs();
            int index = Array.IndexOf(args, argument);
            if (index >= 0 && index + 1 == args.Length)
                throw new BuildFailedException("Missing output path after " + argument);
            string extension = platform == BuildTarget.StandaloneWindows64 ? ".exe" : ".app";
            string path = Path.GetFullPath(index >= 0 ? args[index + 1] : Path.Combine(folder, productName + extension));
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            var target = NamedBuildTarget.Standalone;
            string product = PlayerSettings.productName, identifier = PlayerSettings.GetApplicationIdentifier(target);
            string version = PlayerSettings.bundleVersion;
            var mode = PlayerSettings.fullScreenMode;
            int width = PlayerSettings.defaultScreenWidth, height = PlayerSettings.defaultScreenHeight;
            try
            {
                PlayerSettings.productName = productName;
                if (bundleId == "com.actor.ford.flat") PlayerSettings.bundleVersion = FordRelease.VersionName;
                PlayerSettings.SetApplicationIdentifier(target, bundleId);
                PlayerSettings.fullScreenMode = FullScreenMode.Windowed;
                PlayerSettings.defaultScreenWidth = 1440;
                PlayerSettings.defaultScreenHeight = 900;
                var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
                {
                    scenes = new[] { scene }, locationPathName = path,
                    target = platform,
                    subtarget = (int)StandaloneBuildSubtarget.Player
                });
                if (report.summary.result != BuildResult.Succeeded) throw new BuildFailedException(report.summary.result.ToString());
                if (platform == BuildTarget.StandaloneOSX && Application.platform == RuntimePlatform.OSXEditor)
                {
                    SignBundle("--force --deep --sign -", path);
                    SignBundle("--verify --deep --strict", path);
                }
                Debug.Log($"FORD_ORBIT_PLAYER {path}");
            }
            finally
            {
                PlayerSettings.productName = product;
                PlayerSettings.bundleVersion = version;
                PlayerSettings.SetApplicationIdentifier(target, identifier);
                PlayerSettings.fullScreenMode = mode;
                PlayerSettings.defaultScreenWidth = width;
                PlayerSettings.defaultScreenHeight = height;
            }
        }

        static void SignBundle(string options, string path)
        {
            var command = new System.Diagnostics.ProcessStartInfo("/usr/bin/codesign")
            {
                UseShellExecute = false,
                Arguments = options + " \"" + path.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"",
                RedirectStandardError = true
            };
            using var process = System.Diagnostics.Process.Start(command);
            string error = process.StandardError.ReadToEnd();
            process.WaitForExit();
            if (process.ExitCode != 0) throw new BuildFailedException(error);
        }
    }
}
