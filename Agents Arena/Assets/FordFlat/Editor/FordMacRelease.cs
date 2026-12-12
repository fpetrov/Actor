#if UNITY_EDITOR_OSX
using System.Diagnostics;
using System.IO;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Callbacks;
using UnityEngine;

namespace Actor.Presentation.FordFlat.Editor
{
    internal static class FordMacRelease
    {
#if UNITY_STANDALONE_OSX
        [MenuItem("ACTOR/Vigil/Build universal macOS release")]
        public static void Build()
        {
            var previous = UnityEditor.OSXStandalone.UserBuildSettings.architecture;
            try
            {
                UnityEditor.OSXStandalone.UserBuildSettings.architecture = OSArchitecture.x64ARM64;
                FordFlatBuild.Build();
            }
            finally { UnityEditor.OSXStandalone.UserBuildSettings.architecture = previous; }
        }
#endif

        [PostProcessBuild(950)]
        public static void AddUpdater(BuildTarget target, string path)
        {
            if (target != BuildTarget.StandaloneOSX || PlayerSettings.GetApplicationIdentifier(NamedBuildTarget.Standalone) != "com.actor.ford.flat")
                return;
            var helpers = Path.Combine(path, "Contents", "Helpers");
            Directory.CreateDirectory(helpers);
            string source = Path.Combine(Application.dataPath, "FordFlat/Editor/FordMacUpdater.m.txt");
            string binary = Path.Combine(helpers, "FordUpdater");
            string Quote(string value) => "\"" + value.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
            var compile = new ProcessStartInfo("/usr/bin/xcrun", "clang -x objective-c -fobjc-arc -O2 -arch arm64 -arch x86_64 " +
                "-mmacosx-version-min=12.0 -Wno-deprecated-declarations -framework AppKit -framework Foundation -larchive " +
                Quote(source) + " -o " + Quote(binary)) { UseShellExecute = false, RedirectStandardError = true };
            using var process = Process.Start(compile);
            string report = process.StandardError.ReadToEnd();
            process.WaitForExit();
            if (process.ExitCode != 0) throw new BuildFailedException("macOS updater build failed: " + report);
        }
    }
}
#endif
