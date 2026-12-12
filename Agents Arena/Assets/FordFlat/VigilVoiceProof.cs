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
            string dir = FordNetSession.Arg("--vigil-council-proof");
            bool council = !string.IsNullOrEmpty(dir);
            if (!council) dir = FordNetSession.Arg("--vigil-voice-proof");
            if (string.IsNullOrEmpty(dir) || FordNetSession.Arg("--control-mode") != "actor" ||
                !FordNetSession.Arg("--ford-api").StartsWith("http://127.0.0.1:", System.StringComparison.Ordinal))
                return;
            var game = FindFirstObjectByType<FordVillage>();
            if (game) game.StartCoroutine(game.RecordVoiceScreens(Path.GetFullPath(dir),council));
        }

        private IEnumerator RecordVoiceScreens(string directory, bool council)
        {
            Directory.CreateDirectory(directory);
            float cutoff = Time.realtimeSinceStartup + (council ? 230 : 90);
            IEnumerator Snap(string name)
            {
                yield return new WaitForEndOfFrame();
                string path = Path.Combine(directory,name + ".png");
                ScreenCapture.CaptureScreenshot(path);
                while (!File.Exists(path) && Time.realtimeSinceStartup < cutoff) yield return null;
                Debug.Log((council ? "VIGIL_COUNCIL_FRAME " + name + " phase=" + councilPhase :
                    "VIGIL_VOICE_FRAME " + name + " visible=" + voiceShown.Count) +
                    " size=" + Screen.width + "x" + Screen.height + " scale=" + HudScale);
            }
            if (council)
            {
                bool HeardCouncil(bool response)
                {
                    if (!NetGuest || !CanReadCouncil || councilPhase != CouncilPhase.Discussion) return false;
                    var messages = Book(localResident).lines;
                    int own = messages.FindLastIndex(r => r.mode == Voice.Council && r.day == councilLastDay &&
                        r.speaker == localResident);
                    if (own < 0 || !response) return own >= 0;
                    return CouncilRemaining <= 5 && Time.timeSinceLevelLoad - messages[own].at <= 5 &&
                        messages.FindLastIndex(r => r.mode == Voice.Council && r.speaker != localResident) > own;
                }
                while (!HeardCouncil(false))
                {
                    if (Time.realtimeSinceStartup >= cutoff) yield break;
                    yield return null;
                }
                yield return Snap("01-statement");
                while (!HeardCouncil(true))
                {
                    if (Time.realtimeSinceStartup >= cutoff || councilPhase != CouncilPhase.Discussion) yield break;
                    yield return null;
                }
                yield return Snap("02-response");
                // The Actor client does not poll the user's physical devices.
                // Bind the active seat and use just the normal read-only tab.
                float w = HudSurface.width / HudScale, h = HudSurface.height / HudScale;
                UpdateCouncilHudInput(null, null, w, h, HudScale);
                ReadCouncilJournal(null, CouncilJournalTab(w).center, w, h, false, true);
                if (!councilJournal) yield break;
                yield return Snap("03-history");
                CloseCouncilDraft();
                while (councilPhase != CouncilPhase.Voting)
                {
                    if (Time.realtimeSinceStartup >= cutoff) yield break;
                    yield return null;
                }
                yield return Snap("04-ballot");
                if (Time.realtimeSinceStartup < cutoff)
                    File.WriteAllText(Path.Combine(directory,"ready.txt"), "Captured four council views");
                yield break;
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
