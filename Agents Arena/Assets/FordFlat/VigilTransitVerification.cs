#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Evaluator-only costs. No path matrix is included in a player build,
        // an observation, the packaged handbook or a planner's state.
        [Serializable] private struct TravelNode
        {
            public float x, y;
            public int roost;
            public Vector2 Point => new(x, y);
        }

        [Serializable] private sealed class TravelGrid
        {
            public int version = 2, hz = FordMotion.Hz, seed;
            public float speed = ChangedSpeed, radius = 14, duration = BatFlightSeconds;
            public List<TravelNode> points = new();
            public List<int> ticks = new();
            public List<bool> boarding = new();
            public List<int> extra = new();
        }

        public string VigilTravelMatrix(Action<string> report)
        {
            // A lobby can already have shown a random selection of altars.
            // Use the same isolated draw as a seeded watch, then restore it.
            var args = Environment.GetCommandLineArgs();
            int arg = Array.IndexOf(args, "-vigilTransitSeed");
            int seed = arg >= 0 ? int.Parse(args[arg+1], System.Globalization.CultureInfo.InvariantCulture) : 1701;
            var oldStones = stones;
            var oldDistricts = districts.ToArray();
            var oldStudy = study;
            int oldDay = watchDay;
            var oldFeet = feet;
            var oldPlaces = (Vector2[])roosts.Clone();
            var oldOpen = (bool[])roostOpen.Clone();
            try
            {
                stones = new List<Stone>(oldStones.Count);
                foreach (var _ in oldStones) stones.Add(new Stone());
                districts.Sort(StringComparer.Ordinal);
                study = StudyStreams.Open(true, "1", seed.ToString(System.Globalization.CultureInfo.InvariantCulture), 1);
                watchDay = 1;
                feet = flatView.StartAt;
                RaiseStones();
                IndexSolidAltars();
                Array.Clear(roostOpen, 0, roostOpen.Length);
                PrepareMonsterRoosts();
                return MeasureTravel(report, seed);
            }
            finally
            {
                study = oldStudy;
                watchDay = oldDay;
                feet = oldFeet;
                stones = oldStones;
                districts.Clear();
                districts.AddRange(oldDistricts);
                IndexSolidAltars();
                oldPlaces.CopyTo(roosts, 0);
                oldOpen.CopyTo(roostOpen, 0);
            }
        }

        private string MeasureTravel(Action<string> report, int seed)
        {
            var sample = new TravelGrid {seed = seed};
            void Add(Vector2 point, int roost = -1)
            {
                foreach (var known in sample.points)
                    if (known.Point == point) return;
                if (!CanStand(point)) throw new InvalidOperationException("Expected an open travel endpoint");
                sample.points.Add(new TravelNode {x = point.x, y = point.y, roost = roost});
            }
            for (int i = 0; i < roosts.Length; ++i)
                if (roostOpen[i]) Add(roosts[i], i);
            Add(flatView.StartAt);
            Add(CouncilBellDoor);
            Add(witchKeeper.counter);
            Add(engineerKeeper.counter);
            foreach (var site in worksites) Add(site.door);
            foreach (var group in VillageJobBook)
                foreach (var order in group)
                    foreach (var stop in order.stops) Add(JobWaypoint(stop));

            int stalls = 0, blocked = 0, unresolved = 0;
            try
            {
                foreach (var source in sample.points)
                    foreach (var target in sample.points)
                    {
                        StopVigilRoute();
                        vigilGoal = target.Point;
                        vigilWithin = sample.radius;
                        var at = source.Point;
                        var last = at;
                        int progress = 0, ticks = 0;
                        bool Arrived() => (at - target.Point).sqrMagnitude <= sample.radius * sample.radius;
                        while (!Arrived() && ticks < 50 * FordMotion.Hz)
                        {
                            Vector2 aim = VigilSteer(at, ticks * FordMotion.Step, sample.speed);
                            at = AdvanceMap(at, FordMotion.Axis.Of(aim), sample.speed);
                            ++ticks;
                            if ((last - at).sqrMagnitude > 16) { last = at; progress = ticks; }
                            if (ticks - progress > 2.5f * FordMotion.Hz) break;
                        }
                        bool ready = Arrived() && target.roost >= 0 && RoostAt(at) == target.roost;
                        sample.ticks.Add(Arrived() ? ticks : -1);
                        sample.boarding.Add(ready);
                        if (!Arrived()) ++stalls;
                        if (target.roost >= 0 && !ready) ++blocked;
                        if ((!Arrived() || target.roost >= 0 && !ready) && stalls + blocked <= 12)
                        {
                            var next = vigilWaypoint < vigilPath.Count ? vigilPath[vigilWaypoint] : target.Point;
                            var prev = vigilWaypoint > 0 && vigilWaypoint <= vigilPath.Count ?
                                vigilPath[vigilWaypoint-1] : source.Point;
                            Debug.LogWarning($"VIGIL_ROUTE_DIAGNOSTIC from={source.Point} to={target.Point} " +
                                $"at={at} waypoint={vigilWaypoint}/{vigilPath.Count} prev={prev} next={next} " +
                                $"open={CanStand(next)} segment={OpenSegment(at,next)} ticks={ticks}");
                        }
                        // Reproduce a single closer approach when proximity
                        // alone did not confer eligibility. Preserve the raw
                        // first pass above for the original comparison.
                        int extra = 0;
                        if (target.roost >= 0 && !ready)
                        {
                            if (Arrived())
                            {
                                StopVigilRoute();
                                vigilGoal = target.Point;
                                vigilWithin = 4;
                                while (extra < 3 * FordMotion.Hz && RoostAt(at) != target.roost &&
                                       (at - target.Point).sqrMagnitude > 16)
                                {
                                    var aim = VigilSteer(at, extra * FordMotion.Step, sample.speed);
                                    at = AdvanceMap(at, FordMotion.Axis.Of(aim), sample.speed);
                                    ++extra;
                                }
                            }
                            if (RoostAt(at) != target.roost) { extra = -1; ++unresolved; }
                        }
                        sample.extra.Add(extra);
                    }
            }
            finally { StopVigilRoute(); }
            var message = $"VIGIL_TRANSIT points={sample.points.Count} legs={sample.ticks.Count} " +
                $"stalled={stalls} blocked={blocked} unresolved={unresolved} hz={sample.hz} " +
                $"radius={sample.radius} seed={sample.seed}";
            Debug.Log(message);
            report(message);
            return JsonUtility.ToJson(sample);
        }
    }
}
#endif
