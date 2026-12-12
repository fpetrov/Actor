#if UNITY_EDITOR
using System;
using System.IO;
using System.Text;
using Unity.Profiling;
using UnityEngine;
using Stopwatch = System.Diagnostics.Stopwatch;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // The Editor can report a constant zero for GetAllocatedBytesForCurrentThread.
        // Count GC.Alloc samples on this thread instead. Warm up and demonstrate
        // that the probe sees real objects before using zero as a result.
        private sealed class AllocationProbe : IDisposable
        {
            private ProfilerRecorder events;
            internal AllocationProbe()
            {
                events = ProfilerRecorder.StartNew(ProfilerCategory.Internal, "GC.Alloc", 16384,
                    ProfilerRecorderOptions.CollectOnlyOnCurrentThread);
                End();
                long before = GC.GetAllocatedBytesForCurrentThread();
                Start();
                for (int i = 0; i < 8; ++i) GC.KeepAlive(new byte[4096]);
                int count = End();
                long delta = GC.GetAllocatedBytesForCurrentThread() - before;
                Start();
                int empty = End();
                Debug.Log($"VIGIL_ALLOC objects=8 bytesAtLeast=32768 monoDelta={delta} events={count} empty={empty}");
                if (count < 8 || empty != 0)
                {
                    Dispose();
                    throw new InvalidOperationException("Could not calibrate Unity GC.Alloc recorder");
                }
            }
            internal void Start()
            {
                events.Reset();
                events.Start();
            }
            internal int End()
            {
                events.Stop();
                if (events.Count >= events.Capacity)
                    throw new InvalidOperationException("GC.Alloc sample capacity exhausted");
                return events.Count;
            }
            public void Dispose() => events.Dispose();
        }

        // Exercise the actual full state writer, client reader and owner-only
        // protobuf projection. Transport, scene setup and array copies are out
        // of band. Only the first guest decodes. Nobody learns a peer's book.
        private void VerifyConversationTraffic(RoomProjectionCheck room, FordVillage client)
        {
            const int samples = 128;
            using var counter = new AllocationProbe();
            var packets = new byte[2 * samples][];
            var times = new long[samples];
            var text = new string('Ж', LocalLetters);
            var stress = new string('—', MeetingLetters);
            using var buffer = new MemoryStream(8192);
            using var old = new BinaryWriter(buffer, Encoding.UTF8, true);
            using var compact = new StateWriter(buffer);
            int Profile(BinaryWriter writer)
            {
                buffer.SetLength(0);
                writer.Write(.313f);
                counter.Start();
                for (int n = 0; n < samples; ++n) writer.Write(.313f);
                return counter.End();
            }
            int referenceCost = Profile(old);
            int compactCost = Profile(compact);
            Debug.Log($"VIGIL_PRIMITIVE singles={samples} stock={referenceCost} optimized={compactCost}");
            room.Check(compactCost == 0, "Writing floating-point fields avoids a temporary array");
            foreach (float value in new[] { .01f, 0f, -0f, -320.75f, float.Epsilon, float.MaxValue,
                                             float.NegativeInfinity, float.PositiveInfinity, float.NaN })
            {
                buffer.SetLength(0);
                old.Write(value);
                compact.Write(value);
                if (buffer.Length != 8 || !buffer.GetBuffer().AsSpan(0,4).SequenceEqual(buffer.GetBuffer().AsSpan(4,4)))
                    throw new InvalidDataException("Different wire representation of a float");
            }
            room.Check(ValidSpeech(text, LocalLetters) && ValidSpeech(stress, MeetingLetters),
                       "Traffic stress strings use supported glyphs at both length limits");

            void Metrics(string phase, int count, int bytes, long allocations, long[] durations)
            {
                Array.Sort(durations);
                double Us(int q) => durations[q * samples / 100] * 1e6 / Stopwatch.Frequency;
                Debug.Log(FormattableString.Invariant($"VIGIL_WIRE step={phase} lines={count} n={samples} maxBytes={bytes} p50us={Us(50):F2} p95us={Us(95):F2} p99us={Us(99):F2} allocEvents={allocations}"));
            }

            var writers = new Resident[8];
            var names = new string[8];
            for (int i = 0; i < writers.Length; ++i)
            {
                writers[i] = netSeats[i + 1];
                names[i] = VillageName(writers[i]);
            }

            using var reference = new BinaryWriter(netBuffer, Encoding.UTF8, true);
            var production = netWriter;
            var baseline = new long[samples];
            foreach (int count in new[] {0, 8, Earshot.Limit})
            {
                ears.Clear();
                client.ears.Clear();
                room.Project(1);
                bool packed = true;
                int peak = 0;
                long total = 0;
                long original = 0;
                void Encode(BinaryWriter writer, int tick, long[] costs, ref long allocations)
                {
                    netWriter = writer;
                    bool measure = tick >= samples;
                    if (measure) counter.Start();
                    long start = Stopwatch.GetTimestamp();
                    for (int peer = 8; peer >= 1; --peer)
                    {
                        NetSendState(peer);
                        peak = Math.Max(peak, (int)netBuffer.Length);
                        packed &= Book(writers[peer - 1]).written == Book(writers[peer - 1]).serial;
                    }
                    long cost = Stopwatch.GetTimestamp() - start;
                    if (measure) allocations += counter.End();
                    else if (tick >= 0) costs[tick] = cost;
                }
                // Fill the bounded journal directly to isolate accounting from
                // hearing. The 24 longest lines are a stress case and cannot
                // be submitted in one tick at ordinary per-speaker limits.
                for (int tick = -4; tick < 2 * samples; ++tick)
                {
                    foreach (var listener in writers)
                    {
                        var book = Book(listener);
                        for (int n = 0; n < count; ++n)
                        {
                            bool full = count == Earshot.Limit;
                            book.Hear(watchDay, full ? Voice.Council : Voice.Talk, writers[n % 8],
                                      null, names[n % 8], full ? stress : text);
                        }
                    }
                    ++netSerial;
                    // Alternate order. Rewind only the private send cursors.
                    // This fixture has no sockets, so the receiver sees a single copy.
                    bool first = (tick & 1) == 0;
                    try
                    {
                        if (tick == -1)
                        {
                            for (int peer = 1; peer <= 8; ++peer)
                            {
                                var journal = Book(writers[peer - 1]);
                                int cursor = journal.written;
                                netWriter = reference;
                                NetSendState(peer);
                                byte[] previous = netBuffer.ToArray();
                                journal.written = cursor;
                                netWriter = production;
                                NetSendState(peer);
                                packed &= previous.AsSpan().SequenceEqual(
                                    netBuffer.GetBuffer().AsSpan(0, (int)netBuffer.Length));
                                journal.written = cursor;
                            }
                        }
                        if (first) Encode(production, tick, times, ref total);
                        else Encode(reference, tick, baseline, ref original);
                        var packet = netBuffer.ToArray();
                        foreach (var listener in writers) Book(listener).written -= count;
                        if (first) Encode(reference, tick, baseline, ref original);
                        else Encode(production, tick, times, ref total);
                        packed &= packet.AsSpan().SequenceEqual(netBuffer.GetBuffer().AsSpan(0, (int)netBuffer.Length));
                        if (tick >= 0) packets[tick] = packet;
                    }
                    finally { netWriter = production; }
                }
                Metrics("stock8", count, peak, original, baseline);
                Metrics("server8", count, peak, total, times);
                room.Check(total <= original, "The state writer stays within the stock writer's GC budget");
                room.Check(packed && peak < 32768,
                           $"Bounded and byte-identical packets for all eight guests with {count} pending lines");
                room.AsControlledGuest(() =>
                {
                    int largest = 0;
                    total = 0;
                    for (int i = 0; i < packets.Length; ++i)
                    {
                        var packet = packets[i];
                        if (i >= samples) counter.Start();
                        long start = Stopwatch.GetTimestamp();
                        client.NetReceiveState(packet, packet.Length);
                        if (i >= samples) total += counter.End();
                        else times[i] = Stopwatch.GetTimestamp() - start;
                    }
                    Metrics("client1", count, packets[0].Length, total, times);
                    var book = client.Book(client.localResident);
                    int expected = Math.Min(Earshot.Limit, count * packets.Length);
                    room.Check(book.lines.Count == expected && book.serial == Book(writers[0]).serial,
                               $"The receiver keeps the newest {expected} lines after a {count} line burst");
                    client.VigilWatch().CalculateSize();
                    total = 0;
                    for (int i = 0; i < 2 * samples; ++i)
                    {
                        if (i >= samples) counter.Start();
                        long start = Stopwatch.GetTimestamp();
                        var projection = client.VigilWatch();
                        largest = Math.Max(largest, projection.CalculateSize());
                        if (i >= samples) total += counter.End();
                        else times[i] = Stopwatch.GetTimestamp() - start;
                    }
                    Metrics("watch1", count, largest, total, times);
                    var owner = client.VigilWatch();
                    room.Check(owner.Earshot.Recent.Count == expected &&
                               (expected == 0 || owner.Earshot.Recent[expected - 1].Number == book.serial),
                               $"Owner tail survives projection after {count} pending lines");
                });
            }
        }
    }
}
#endif
