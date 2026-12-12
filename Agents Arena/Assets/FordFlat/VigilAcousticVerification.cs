#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using UnityEngine;
using Stopwatch = System.Diagnostics.Stopwatch;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private void VerifyVigilHearing(RoomProjectionCheck room)
        {
            // Eliminate the random altar draw from both CanStand and
            // OpenSegment by testing points valid in every altar layout.
            var saved = solidAltars.ToArray();
            try
            {
                solidAltars.Clear();
                for (int i = 0; i < wildMap.sites.Length; ++i) solidAltars.Add(i);
                MeasureVigilHearing(room);
            }
            finally
            {
                solidAltars.Clear();
                solidAltars.AddRange(saved);
            }
        }

        private void MeasureVigilHearing(RoomProjectionCheck room)
        {
            var bounds = new Rect(0, 0, 1024, 1024);
            VigilAcoustics Build(params Rect[] walls) =>
                new(bounds, walls, Array.Empty<VigilAcoustics.Screen>());
            var outside = Build();
            var start = new Vector2(100, 100);
            foreach (var mode in new[] { Voice.Talk, Voice.Whisper, Voice.Call, Voice.Aside })
            {
                var end = start + Vector2.right * VigilAcoustics.Range(mode);
                room.Check(outside.Hears(start, end, mode) &&
                           !outside.Hears(start, end + Vector2.right * .01f, mode), $"Exact {mode} edge");
            }
            room.Check(!outside.Hears(start, start, Voice.Council) &&
                       !outside.Hears(start, new Vector2(float.NaN, 80), Voice.Call) &&
                       !outside.Hears(new Vector2(-1, 95), start, Voice.Call), "No unknown, invalid or off-map sound");
            var shed = Build(new Rect(300, 300, 100, 80));
            var a = new Vector2(288, 316);
            var b = new Vector2(316, 288);
            room.Check(!shed.Clear(a, b) && !shed.Hears(a, b, Voice.Whisper) && shed.Hears(a, b, Voice.Talk),
                       "A corner can carry normal speech but stops a whisper");
            var left = new Vector2(294, 340);
            var right = new Vector2(406, 340);
            room.Check(!shed.Hears(left, right, Voice.Talk) && shed.Hears(left, right, Voice.Call) &&
                       !shed.Hears(left, right, Voice.Talk), "Two bends exhaust talk range and cache is mode specific");
            room.Check(!shed.Hears(left, new Vector2(350, 340), Voice.Call), "A voice cannot reach inside a wall");
            var sealedRoom = Build(new Rect(250, 250, 100, 1), new Rect(250, 349, 100, 1),
                                  new Rect(250, 250, 1, 100), new Rect(349, 250, 1, 100));
            room.Check(!sealedRoom.Hears(new Vector2(300, 300), a + Vector2.up * 55, Voice.Call) &&
                       sealedRoom.Hears(new Vector2(300, 300), a, Voice.Whisper), "Closed enclosure isolates its occupants");
            var partition = Build(new Rect(301.2f, 0, .03f, 1024));
            room.Check(!partition.Hears(new Vector2(301, 110), new Vector2(302, 110), Voice.Aside) &&
                       !partition.Hears(new Vector2(301, 110), new Vector2(302, 110), Voice.Call),
                       "Thin partition blocks both personal and projected speech");
            var fence = new VigilAcoustics(bounds, Array.Empty<Rect>(),
                new[] { new VigilAcoustics.Screen(new Rect(120, 80, 1, 50), 10) });
            room.Check(fence.Hears(start, start + Vector2.right * 38, Voice.Whisper) &&
                       !fence.Hears(start, start + Vector2.right * 39, Voice.Whisper), "Fence charges a known audible distance");
            var timer = Stopwatch.StartNew();
            var world = Hearing;
            timer.Stop();
            double initial = timer.Elapsed.TotalMilliseconds;
            room.Check(world.WallCount == 22 && world.NodeCount > 0, "Ground catalogs and placed village walls agree");

            var dice = new System.Random(601253);
            const int n = 4096;
            var sources = new Vector2[n];
            var ears = new Vector2[n];
            int tested = 0, attempts = 0;
            while (tested < n && attempts++ < n * 40)
            {
                var source = new Vector2(dice.Next(4, map.width - 4), dice.Next(4, map.height - 4));
                if (!CanStand(source)) continue;
                var listener = source + new Vector2(dice.Next(-280, 281), dice.Next(-280, 281));
                if (!CanStand(listener)) continue;
                sources[tested] = source;
                ears[tested++] = listener;
            }
            room.Check(tested == n, "Real walkable listener and speaker pairs on the current map");
            foreach (var mode in new[] { Voice.Whisper, Voice.Talk, Voice.Call })
            {
                int circle = 0, visible = 0, open = 0, heard = 0, around = 0, asymmetric = 0, escaped = 0;
                float radius = VigilAcoustics.Range(mode);
                var samples = new long[n];
                for (int i = 0; i < n; ++i)
                {
                    var from = sources[i];
                    var to = ears[i];
                    bool near = (to - from).sqrMagnitude <= radius * radius;
                    bool clear = near && world.Clear(from, to);
                    if (near) ++circle;
                    if (clear) ++visible;
                    if (near && OpenSegment(from, to)) ++open;
                    bool value = world.Hears(from, to, mode);
                    if (value)
                    {
                        ++heard;
                        if (!clear) ++around;
                        if (!near) ++escaped;
                    }
                    if (value != world.Hears(to, from, mode)) ++asymmetric;
                }
                long before = GC.GetAllocatedBytesForCurrentThread();
                int checksum = 0;
                for (int i = 0; i < n; ++i)
                {
                    long then = Stopwatch.GetTimestamp();
                    if (world.Hears(sources[i], ears[i], mode)) ++checksum;
                    samples[i] = Stopwatch.GetTimestamp() - then;
                }
                long allocated = GC.GetAllocatedBytesForCurrentThread() - before;
                Array.Sort(samples);
                double Us(int q) => samples[q] * 1000000.0 / Stopwatch.Frequency;
                Debug.Log(FormattableString.Invariant($"VIGIL_SOUND {mode} setupMs={initial:F3} nodes={world.NodeCount} n={n} radius={circle} los={visible} walking={open} heard={heard} around={around} outside={escaped} asymmetric={asymmetric} p50us={Us(n/2):F3} p95us={Us(n*95/100):F3} p99us={Us(n*99/100):F3} allocated={allocated}"));
                room.Check(escaped == 0 && asymmetric == 0 && checksum == heard && allocated == 0 &&
                           (mode == Voice.Whisper ? around == 0 : around > 0), $"Consistent bounded {mode} on real pairs");
            }

            // Stress a full room split across an occluded street rather than
            // averaging over a map of largely out-of-range listeners.
            const int bursts = 512;
            var crowd = new Vector2[8];
            var frames = new long[bursts];
            var occluded = new List<int>();
            for (int i = 0; i < n; ++i)
                if ((sources[i] - ears[i]).sqrMagnitude <= 250 * 250 && !world.Clear(sources[i], ears[i]))
                    occluded.Add(i);
            room.Check(occluded.Count > 100, "Multiple obstructed two-sided crowds");
            int delivered = 0;
            long previous = GC.GetAllocatedBytesForCurrentThread();
            for (int burst = 0; burst < bursts; ++burst)
            {
                int k = occluded[burst % occluded.Count];
                for (int seat = 0; seat < 8; ++seat)
                {
                    Vector2 center = seat < 4 ? sources[k] : ears[k];
                    var p = center + new Vector2(seat % 2 * 3, seat % 4 / 2 * 3);
                    crowd[seat] = CanStand(p) ? p : center;
                }
                long then = Stopwatch.GetTimestamp();
                for (int sender = 0; sender < 8; ++sender)
                    for (int target = 0; target < 8; ++target)
                        if (sender != target && world.Hears(crowd[sender], crowd[target], Voice.Call))
                            ++delivered;
                frames[burst] = Stopwatch.GetTimestamp() - then;
            }
            long total = GC.GetAllocatedBytesForCurrentThread() - previous;
            Array.Sort(frames);
            double Cost(int q) => frames[q * bursts / 100] * 1000000.0 / Stopwatch.Frequency;
            Debug.Log(FormattableString.Invariant($"VIGIL_SOUND bursts={bursts} attempts={bursts*56} delivered={delivered} p50us={Cost(50):F3} p95us={Cost(95):F3} p99us={Cost(99):F3} allocated={total}"));
            room.Check(delivered > 0 && delivered < bursts * 56 && total == 0, "Concurrent overlapping zones without managed allocations");
        }
    }
}
#endif
