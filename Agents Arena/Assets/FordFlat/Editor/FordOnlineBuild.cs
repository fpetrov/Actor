using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;

namespace Actor.Presentation.FordFlat.Editor
{
    public static class FordOnlineBuild
    {
        public static void LinuxServer()
        {
            string[] args=Environment.GetCommandLineArgs();
            int at=Array.IndexOf(args,"-fordLinuxServer");
            if (at<0 || at+1>=args.Length) throw new BuildFailedException("Missing -fordLinuxServer path");
            string executable=Path.GetFullPath(args[at+1]);
            Directory.CreateDirectory(Path.GetDirectoryName(executable));
            // The authority uses the village's imported pixel passage mask and sprite pivots.
            // Keep those assets available on a headless, no-graphics player.
            var result=BuildPipeline.BuildPlayer(new BuildPlayerOptions {
                scenes=new[]{FordFlatBuild.Scene}, locationPathName=executable,
                target=BuildTarget.StandaloneLinux64, subtarget=(int)StandaloneBuildSubtarget.Player
            });
            if (result.summary.result!=BuildResult.Succeeded) throw new BuildFailedException(result.summary.result.ToString());
        }
    }
}
