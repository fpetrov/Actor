using System;
using System.Collections;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void StartOnlinePhotographs()
        {
            var args=Environment.GetCommandLineArgs();
            int i=Array.IndexOf(args,"--ford-screen-proof");
            if (i<0 || i+1>=args.Length) return;
            var village=FindFirstObjectByType<FordVillage>();
            if (village) village.StartCoroutine(village.CaptureOnlineViews(Path.GetFullPath(args[i+1])));
        }
        private IEnumerator CaptureOnlineViews(string directory)
        {
            Directory.CreateDirectory(directory);
            float deadline=Time.realtimeSinceStartup+100;
            while (!NetGuest || net.Peers.Length<2)
            {
                if (Time.realtimeSinceStartup>=deadline) yield break;
                yield return null;
            }
            IEnumerator Take(string title)
            {
                yield return new WaitForEndOfFrame();
                string path=Path.Combine(directory,title+".png");
                ScreenCapture.CaptureScreenshot(path);
                for(int i=0;i<180 && !File.Exists(path);i++) yield return null;
            }
            onlineMenu=true;
            yield return Take("01-room");
            CloseOnlineMenu();
            yield return new WaitForSecondsRealtime(.3f);
            yield return Take("02-village");
            // Travel through the same eased quarter-turn used by Q/E on this client.
            for(int i=1;i<8;i++)
            {
                quarterTurn=flatView.TakeTurn(1,0)!=0?flatView.TargetBearing:quarterTurn;
                turnStart=viewAngle; turnTarget=viewAngle+Mathf.DeltaAngle(viewAngle,quarterTurn*45f);
                initialTurnVelocity=turnVelocity; turnProgress=0;
                yield return new WaitForSecondsRealtime(.55f);
                yield return Take("view-"+i);
            }
            File.WriteAllText(Path.Combine(directory,"ready.txt"),"Eight views captured from a connected graphical player.");
        }
    }
}
