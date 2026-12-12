using System;
using System.Collections.Generic;
using System.Globalization;
using UnityEngine;
using Random = System.Random;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // No client commands or matchmaking fields control the streams. Only
        // the operator of an explicitly loopback-bound authority can opt in.
        private enum Draw { Roles = 1, Order, Workshop, Stock, Altar, Sky, Council, Patrol }

        private sealed class StudyStreams
        {
            private readonly int seed, round;
            private readonly Dictionary<(Draw, int), Random> streams = new();

            private StudyStreams(int value, int watch) { seed = value; round = watch; }

            public static StudyStreams Open(bool authority, string loopback, string value, int watch)
            {
                if (!authority || loopback != "1" || string.IsNullOrEmpty(value)) return null;
                if (!int.TryParse(value, NumberStyles.None, CultureInfo.InvariantCulture, out int seed))
                    throw new ArgumentException("Expected a nonnegative local study seed");
                return new StudyStreams(seed, watch);
            }

            public Random Get(Draw source, int seat = 0)
            {
                if (!streams.TryGetValue((source, seat), out var stream))
                {
                    // Explicit arithmetic avoids randomized string and tuple hashes.
                    uint x = unchecked((uint)seed * 2654435761u + (uint)round * 2246822519u
                        + (uint)source * 3266489917u + (uint)seat * 668265263u);
                    x = unchecked((x ^ x >> 16) * 0x7feb352du);
                    x = unchecked((x ^ x >> 15) * 0x846ca68bu);
                    stream = new Random((int)((x ^ x >> 16) & 0x7fffffffu));
                    streams.Add((source, seat), stream);
                }
                return stream;
            }
        }

        private StudyStreams study;

        private void BeginStudy()
        {
            channels = StudyChannels(NetAuthority, Environment.GetEnvironmentVariable("FORD_LOOPBACK_ONLY"),
                Environment.GetEnvironmentVariable("FORD_STUDY_CHANNELS"));
            if (NetAuthority && Environment.GetEnvironmentVariable("FORD_LOOPBACK_ONLY") == "1")
                Debug.Log("VIGIL_CHANNELS " + (int)channels);
            study = StudyStreams.Open(NetAuthority, Environment.GetEnvironmentVariable("FORD_LOOPBACK_ONLY"),
                Environment.GetEnvironmentVariable("FORD_STUDY_SEED"), netRound + 1);
            if (study == null) return;
            // The lobby may already have shuffled the list while rendering.
            districts.Sort(StringComparer.Ordinal);
            Debug.Log("VIGIL_STUDY seeded-v1");
        }
    }
}
