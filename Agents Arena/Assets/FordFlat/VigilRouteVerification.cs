#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private void VerifyVigilRoutes(Action<string> report)
        {
            foreach (float speed in new[] {TravellerSpeed, TravellerSpeed * 1.18f, ChangedSpeed})
                VerifyVigilRoutes(report, speed);
        }

        private void VerifyVigilRoutes(Action<string> report, float speed)
        {
            int routes = 0, stalled = 0, late = 0;
            var duration = new List<double>();
            var timer = new System.Diagnostics.Stopwatch();
            void Travel(string label, Vector2 start, Vector2 destination, float radius, bool fresh = false)
            {
                ++routes;
                StopVigilRoute();
                vigilGoal = destination;
                vigilWithin = radius;
                Vector2 at = start, last = start;
                double progress = 0, elapsed = 0;
                timer.Restart();
                for (int tick = 0; tick < 50 * FordMotion.Hz; tick++)
                {
                    elapsed = tick * FordMotion.Step;
                    Vector2 aim = VigilSteer(at, elapsed, speed);
                    if ((at - destination).sqrMagnitude <= radius * radius) break;
                    var axis = FordMotion.Axis.Of(aim);
                    at = AdvanceMap(at, axis, speed);
                    if ((last - at).sqrMagnitude > 16) { last = at; progress = elapsed; }
                    if (elapsed - progress > 2.5) break;
                }
                timer.Stop();
                duration.Add(timer.Elapsed.TotalMilliseconds);
                if ((at - destination).sqrMagnitude > radius * radius)
                {
                    ++stalled;
                    Vector2 next = vigilWaypoint < vigilPath.Count ? vigilPath[vigilWaypoint] : destination;
                    if (stalled <= 12) Debug.LogWarning($"VIGIL_STALL {label} from={start} goal={destination} at={at} next={next} valid={CanStand(next)} t={elapsed:F2}");
                }
                else if (fresh && elapsed > Mathf.Max(16, 10 + Vector2.Distance(start, destination) / 26))
                    ++late;
            }

            int index = 0;
            foreach (var group in VillageJobBook)
                foreach (var order in group)
                {
                    Vector2 at = flatView.StartAt;
                    foreach (var stop in order.stops)
                    {
                        var goal = JobWaypoint(stop);
                        Travel("field-" + ++index, at, goal, 10, stop.work == JobWork.Fresh);
                        at = goal;
                    }
                }
            foreach (var site in worksites) Travel("bench-" + site.trade, flatView.StartAt, site.door, 12);
            Travel("shop", flatView.StartAt, witchKeeper.counter, 18);
            Travel("engineer", flatView.StartAt, engineerKeeper.counter, 18);
            Travel("belfry", flatView.StartAt, CouncilBellDoor, 15);
            Travel("ferry-west", jobApproaches[(int)JobPlace.Ferry], jobApproaches[(int)JobPlace.WestOil], 14);
            StopVigilRoute();
            duration.Sort();
            var receipt = $"VIGIL_TRAVEL speed={speed:F2} legs={index} routes={routes} stalled={stalled} late={late} " +
                $"wall_p50_ms={duration[routes/2]:F3} wall_p95_ms={duration[routes*95/100]:F3}";
            Debug.Log(receipt);
            if (stalled != 0 || late != 0) throw new InvalidOperationException(receipt);
            report(receipt);
        }
    }
}
#endif
