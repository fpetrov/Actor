#if UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN
using System;
using System.IO;
using UnityEngine;
using Stopwatch = System.Diagnostics.Stopwatch;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Passive, finite probe for the loopback exercise in scripts/vigil_frames.py.
        // Do not save words, names, coordinates, roles or per-person identifiers.
        private sealed class VoiceFrameTrace
        {
            private struct Paint
            {
                internal int frame, serial, shown, pending, collections;
                internal long time, work;
            }

            private readonly string directory;
            private readonly Paint[] frames = new Paint[16384];
            private int count;
            internal long started;

            internal VoiceFrameTrace(string path)
            {
                directory = Path.GetFullPath(path);
                Directory.CreateDirectory(directory);
            }

            internal bool End(FordVillage village, Earshot book)
            {
                long end = Stopwatch.GetTimestamp();
                int shown = 0, pending = 0;
                foreach (var label in village.voiceShown)
                    if (label.row.number is > 0 and <= 24) shown |= 1 << (label.row.number - 1);
                foreach (var label in village.voiceLabels)
                    if (label.until == 0) pending++;
                frames[count++] = new Paint {
                    frame = Time.frameCount, time = started, work = end - started,
                    serial = book.serial, shown = shown, pending = pending, collections = GC.CollectionCount(0)
                };
                if (count < frames.Length && started - frames[0].time < 46L * Stopwatch.Frequency) return false;
                // No file I/O, formatting or per-frame logging during sampling.
                string path = Path.Combine(directory, "paints.tsv");
                using (var output = new StreamWriter(new FileStream(path + ".part", FileMode.CreateNew, FileAccess.Write)))
                {
                    output.WriteLine(FormattableString.Invariant(
                        $"v1\t{Screen.width}\t{Screen.height}\t{Application.targetFrameRate}\t{QualitySettings.vSyncCount}\t{Stopwatch.Frequency}"));
                    for (int i = 0; i < count; i++)
                    {
                        var p = frames[i];
                        output.WriteLine(FormattableString.Invariant(
                            $"{p.frame - frames[0].frame}\t{p.time - frames[0].time}\t{p.work}\t{p.serial}\t{p.shown}\t{p.pending}\t{p.collections - frames[0].collections}"));
                    }
                }
                File.Move(path + ".part", path);
                Debug.Log("VIGIL_PAINTS frames=" + count);
                return true;
            }
        }

        private VoiceFrameTrace voiceTrace;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void StartVoiceTiming()
        {
            if (Application.isBatchMode || FordNetSession.Arg("--control-mode") != "actor") return;
            string directory = FordNetSession.Arg("--vigil-frame-proof");
            if (string.IsNullOrWhiteSpace(directory) ||
                !Uri.TryCreate(FordNetSession.Arg("--ford-api"), UriKind.Absolute, out var api) ||
                api.Scheme != "http" || api.Host != "127.0.0.1" || !api.IsLoopback) return;
            var village = FindFirstObjectByType<FordVillage>();
            if (village) village.voiceTrace = new VoiceFrameTrace(directory);
        }

        private void MeasureVoiceLabels(Earshot book, float w, float h, float bottom)
        {
            voiceTrace.started = Stopwatch.GetTimestamp();
            DrawVoiceLabels(book,w,h,bottom);
            if (voiceTrace.End(this,book)) voiceTrace = null;
        }
    }
}
#endif
