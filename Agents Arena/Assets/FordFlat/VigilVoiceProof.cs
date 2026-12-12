#if UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN
using System.Collections;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Opt-in graphical recipient for scripts/vigil_room.py. Only observes
        // its own real packets. Never inject a conversation or a hidden pose.
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void StartVoiceScreens()
        {
            string dir = FordNetSession.Arg("--vigil-voice-proof");
            if (string.IsNullOrEmpty(dir) || FordNetSession.Arg("--control-mode") != "actor" ||
                !FordNetSession.Arg("--ford-api").StartsWith("http://127.0.0.1:", System.StringComparison.Ordinal))
                return;
            var game = FindFirstObjectByType<FordVillage>();
            if (game) game.StartCoroutine(game.RecordVoiceScreens(Path.GetFullPath(dir)));
        }

        private IEnumerator RecordVoiceScreens(string directory)
        {
            Directory.CreateDirectory(directory);
            float cutoff = Time.realtimeSinceStartup + 90;
            IEnumerator Snap(string name)
            {
                yield return new WaitForEndOfFrame();
                string path = Path.Combine(directory,name + ".png");
                ScreenCapture.CaptureScreenshot(path);
                while (!File.Exists(path) && Time.realtimeSinceStartup < cutoff) yield return null;
                Debug.Log("VIGIL_VOICE_FRAME " + name + " visible=" + voiceShown.Count +
                    " size=" + Screen.width + "x" + Screen.height + " scale=" + HudScale);
            }
            for (int step = 1; step <= 4; ++step)
            {
                int wanted = step == 2 ? 3 : step == 3 ? 4 : step == 4 ? 5 : 1;
                while (!NetGuest || !WatchRunning || localResident == null || Book(localResident).serial < wanted)
                {
                    if (Time.realtimeSinceStartup >= cutoff) yield break;
                    yield return null;
                }
                yield return new WaitForSecondsRealtime(.22f);
                if (step == 1) yield return Snap("01-greeting");
                else if (step == 2) yield return Snap("02-crossing");
                else if (step == 3)
                {
                    OpenVoicePage(null);
                    SetVoiceMode(Voice.Aside);
                    voiceText = "Где ты видел следы?";
                    yield return Snap("03-composer");
                    voiceJournal = true;
                    yield return Snap("04-journal");
                    CloseVoicePage();
                }
                else yield return Snap("05-alongside");
            }
            File.WriteAllText(Path.Combine(directory,"ready.txt"), "Captured five personal views");
        }
    }
}
#endif
