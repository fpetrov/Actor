using System;
using System.Collections;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Actor.Presentation.FordFlat.Editor
{
    [InitializeOnLoad]
    public static class FordPatrolVerification
    {
        private const string Pending = "FordPatrolVerification.Active";
        private const BindingFlags Fields = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
        static FordPatrolVerification() => EditorApplication.update += Verify;

        public static void Run()
        {
            EditorSceneManager.OpenScene(FordFlatBuild.Scene);
            SessionState.SetBool(Pending, true);
            EditorApplication.delayCall += EditorApplication.EnterPlaymode;
        }

        private static object Read(object host, string name) =>
            host.GetType().GetField(name, Fields)?.GetValue(host) ?? host.GetType().GetProperty(name, Fields)?.GetValue(host);
        private static void Write(object host, string name, object value) => host.GetType().GetField(name, Fields).SetValue(host, value);
        private static object Call(object host, string name, params object[] args) => host.GetType().GetMethod(name, Fields).Invoke(host, args);
        private static void SetEnum(object host, string name, string value) =>
            Write(host, name, Enum.Parse(host.GetType().GetField(name, Fields).FieldType, value));

        private static void Check(bool success, string title)
        {
            if (!success) throw new InvalidOperationException(title);
            Debug.Log("FORD_PATROL_CHECK " + title);
        }

        private static Vector2 Position(object guard) => (Vector2)Read(guard, "position");
        private static string Phase(object guard) => Read(guard, "phase").ToString();
        private static IEnumerable Rows(FordVillage village) => (IEnumerable)Read(village, "patrols");
        private static object Guard(FordVillage village, byte id) => Rows(village).Cast<object>().First(g => (byte)Read(g, "id") == id);

        private static void Verify()
        {
            if (!SessionState.GetBool(Pending, false) || !EditorApplication.isPlaying || Time.frameCount < 15) return;
            SessionState.SetBool(Pending, false);
            try
            {
                Exercise(UnityEngine.Object.FindAnyObjectByType<FordVillage>());
                EditorApplication.Exit(0);
            }
            catch (Exception ex)
            {
                Debug.LogException(ex);
                EditorApplication.Exit(1);
            }
        }

        private static void Exercise(FordVillage village)
        {
            var court = (Vector2)Read(village, "councilFireAt");
            var me = Read(village, "localResident");
            SetEnum(village, "vigil", "OnWatch");
            Write(village, "watchDay", 1);
            Write(village, "timeOfDay", .74f);
            const int seed = 444;

            Call(village, "RingPatrolBell", seed, Time.timeSinceLevelLoad);
            Check(Read(village, "councilPhase").ToString() == "PatrolRinging" && !Rows(village).Cast<object>().Any(),
                "the bell announces the event before guards exist");
            Call(village, "StepCouncil", 4f);
            Check(Read(village, "councilPhase").ToString() == "PatrolBriefing" &&
                (bool)Read(village, "CouncilClearingOccupied"), "briefing seats travellers at the forest fire");
            Call(village, "StepCouncil", 9f);
            var guards = Rows(village).Cast<object>().ToArray();
            Check(guards.Length == 12 && !(bool)Read(village, "CouncilActive") &&
                ((Vector2)Read(me, "at") - court).sqrMagnitude < 80 * 80, "the briefing releases the travellers and six pairs spawn");
            Check(guards.All(g => Vector2.Distance(Position(g), court) >= 184) &&
                guards.All(g => Vector2.Distance(Position(g), Position(Read(g, "partner"))) >= 23.9f),
                "no route or initial pair touches the council approach");

            var routes = ((IEnumerable)Read(village, "PatrolRoutes")).Cast<object>().ToArray();
            for (int j = 0; j < routes.Length; j++)
            {
                var points = (Vector2[])Read(routes[j], "points");
                for (int i = 0; i < points.Length; i++)
                    CheckArc(village, points[i], points[(i + 1) % points.Length], j);
            }
            Check(true, "all six circuits remain open against active colliders and altars");

            var distance = new float[guards.Length];
            var previous = guards.Select(Position).ToArray();
            var started = (float)Read(village, "patrolAlertAt") - 8;
            var step = (Action<float, float>)village.GetType().GetMethod("StepPatrols", Fields)
                .CreateDelegate(typeof(Action<float, float>), village);
            long patrolTicks = 0;
            for (int frame = 1; frame <= 680; frame++)
            {
                long start = System.Diagnostics.Stopwatch.GetTimestamp();
                step(started + frame * .05f, .05f);
                patrolTicks += System.Diagnostics.Stopwatch.GetTimestamp() - start;
                for (int i = 0; i < guards.Length; i++)
                {
                    Vector2 now = Position(guards[i]);
                    if (!(bool)Call(village, "CanStand", now) || Vector2.Distance(now, court) < 150)
                        throw new InvalidOperationException($"Guard {i} left its walkable safe lane at {now}.");
                    distance[i] += Vector2.Distance(now, previous[i]);
                    previous[i] = now;
                }
            }
            Check(distance.All(d => d > 700), "each pair continues walking a full night segment without idling at a blocker");
            Debug.Log($"FORD_PATROL_COST {patrolTicks * 1000d / System.Diagnostics.Stopwatch.Frequency / 680:F4} ms mean for twelve guards");

            var scout = Guard(village, 4);
            var lane = routes[2];
            var target = new Vector2(974, 744);
            var stand = new Vector2(948, 732);
            Vector2 look = (target - stand).normalized;
            float time = started + 40;
            Write(scout, "position", stand);
            Write(scout, "look", look);
            Write(scout, "nextSearch", 0f);
            Write(me, "at", target);
            Check((bool)Call(village, "PatrolSees", scout, lane, me, true, 100f),
                "a traveller on the open road is visible");
            Write(scout, "look", -look);
            Check(!(bool)Call(village, "PatrolSees", scout, lane, me, true, 100f),
                "a traveller can pass behind the facing direction");
            Vector2 blindPoint = FindOccludedPoint(village, lane, stand);
            Write(me, "at", blindPoint);
            Write(scout, "look", (blindPoint - stand).normalized);
            Check(!(bool)Call(village, "PatrolSees", scout, lane, me, true, 100f) &&
                Vector2.Distance((Vector2)Call(village, "PatrolSightTip", scout, blindPoint - stand), stand) + 3 < Vector2.Distance(blindPoint, stand),
                "a building blocks both spotting and the drawn cone");

            Write(me, "at", target);
            Write(scout, "look", look);
            Write(village, "patrolAlertAt", time + 3);
            Call(village, "StepPatrolWalk", scout, lane, time, 0f);
            Check(Phase(scout) == "Walk", "arrival grace prevents aim even on an exposed traveller");
            Write(village, "patrolAlertAt", time);
            Call(village, "StepPatrolWalk", scout, lane, time, 0f);
            Check(Phase(scout) == "Aim", "spotting begins with a distinct aim pose");
            Call(village, "StepPatrolAim", scout, lane, time + .9f, .05f);
            Check(Phase(scout) == "Aim" && !(bool)Call(village, "IsWoundedResident", me), "the player gets a visible grace window before any hit");

            Write(me, "at", blindPoint);
            Call(village, "StepPatrolAim", scout, lane, time + 1.25f, .05f);
            Check(Phase(scout) == "Chase" && !(bool)Call(village, "IsWoundedResident", me),
                "moving behind cover cancels the shot and starts pursuit");
            Vector2 chaseStart = Position(scout);
            Call(village, "StepPatrolChase", scout, lane, time + 1.3f, .05f);
            Check(Vector2.Distance(Position(scout), chaseStart) <= 48 * .05f + .001f, "a pursuit is slower than walking travellers");
            Call(village, "StepPatrolChase", scout, lane, time + 4.1f, .05f);
            Check(Phase(scout) == "Walk", "unseen targets lose pursuit after under three seconds");
            Write(me, "at", court + new Vector2(48, 0));
            Check(!(bool)Call(village, "PatrolSees", scout, lane, me, false, 500f),
                "the clearing is protected even if a traveller is within a generous test range");

            Call(village, "StartPatrols", seed, time + 10);
            scout = Guard(village, 4);
            Write(scout, "position", stand);
            Write(scout, "look", look);
            Write(me, "at", target);
            time += 20;
            Call(village, "StepPatrolWalk", scout, lane, time, 0f);
            Call(village, "StepPatrolAim", scout, lane, time + 1.25f, .05f);
            Check(Phase(scout) == "Fire", "open sight at the end of the aim emits a travelling bolt");
            Call(village, "StepPatrolShot", scout, lane, time + 1.38f);
            Check(!(bool)Call(village, "IsWoundedResident", me), "a visible shot has travel time");
            Call(village, "StepPatrolShot", scout, lane, time + 1.50f);
            Check(Phase(scout) == "Reload" && (bool)Read(Call(village, "Owner", me), "patrolBleeding") &&
                (float)Call(village, "ResidentMovementScale", me) > 0 &&
                (float)Call(village, "ResidentMovementScale", me) < 1, "a hit starts bleeding and slows the traveller but leaves movement");
            var bag = Read(village, "Bag");
            Call(bag, "Add", FordItem.Bandage, 2);
            int stock = (int)Call(bag, "Total", FordItem.Bandage);
            Check((bool)Call(village, "TryRescueNearby") && !(bool)Call(village, "IsWoundedResident", me) &&
                !(bool)Read(Call(village, "Owner", me), "patrolBleeding") && (int)Call(bag, "Total", FordItem.Bandage) == stock - 1,
                "self-bandaging consumes an inventory bandage and removes the patrol slow");
            Write(village, "feet", target);
            Call(village, "AddSecondTraveller");
            var companion = Read(village, "secondTraveller");
            Write(companion, "at", stand + Vector2.right * 3);
            Call(village, "ApplyPatrolWound", companion);
            Check((bool)Call(village, "TryRescueNearby") && !(bool)Call(village, "IsWoundedResident", companion) &&
                (int)Call(bag, "Total", FordItem.Bandage) == stock - 2, "a nearby partner can spend their own bandage on a bleeding traveller");

            VerifySnapshots(village, scout, time + 1.50f);
            Write(village, "timeOfDay", .25f);
            Call(village, "ResolveWatchDawn");
            Check(!Rows(village).Cast<object>().Any() && (int)Read(village, "watchDay") == 2 &&
                !(bool)Call(village, "ResidentFallen", me) && !(bool)Call(village, "ResidentFallen", companion),
                "the actual dawn removes every guard and leaves both bandaged travellers alive");
            Write(village, "timeOfDay", .74f);
            Call(village, "ConsiderPatrolNight", time + 4);
            Check((int)Read(village, "patrolRolledDay") == 2, "the next dusk rolls again for its own event");
            if (!(bool)Read(village, "PatrolCeremony")) Call(village, "RingPatrolBell", seed + 1, time + 4);
            Call(village, "StepCouncil", 4f);
            Call(village, "StepCouncil", 9f);
            Check(Rows(village).Cast<object>().Count() == 12, "the second event rebuilds the six districts");
            time += 35;
            Write(village, "wolfForm", true);
            Write(village, "morph", 1f);
            Write(village, "vampireNight", false);
            VerifyMonsterShot(village, me, lane, stand, target, time, seed, "grounded werewolf");
            Call(village, "ClearWound", me);

            Write(village, "vampireNight", true);
            Check((bool)Read(village, "VampireForm"), "the traveller is fully transformed into a vampire at night");
            var monster = Call(village, "Owner", me);
            Write(monster, "flightUntil", Time.timeSinceLevelLoad + 4);
            Check(!(bool)Call(village, "PatrolTargetable", me), "a vampire in flight is deliberately immune");
            Write(monster, "flightUntil", 0f);
            VerifyMonsterShot(village, me, lane, stand, target, time + 10, seed + 1, "grounded vampire");
            VerifyCombatClips(village);
            Write(village, "timeOfDay", .25f);
            Call(village, "ResolveWatchDawn");
            Check(!Rows(village).Cast<object>().Any() && (bool)Call(village, "ResidentFallen", me),
                "an untreated patrol wound kills at dawn");
        }

        private static void VerifyMonsterShot(FordVillage village, object monster, object lane, Vector2 stand,
            Vector2 target, float time, int seed, string form)
        {
            Call(village, "StartPatrols", seed, time - 12);
            var guard = Guard(village, 4);
            Write(guard, "position", stand);
            Write(guard, "look", (target - stand).normalized);
            Write(monster, "at", target);
            Call(village, "StepPatrolWalk", guard, lane, time, 0f);
            bool acquired = Phase(guard) == "Aim" && ReferenceEquals(Read(guard, "target"), monster);
            Call(village, "StepPatrolAim", guard, lane, time + 1.26f, .05f);
            bool fired = Phase(guard) == "Fire";
            Call(village, "StepPatrolShot", guard, lane, time + 1.51f);
            Check(acquired && fired && (bool)Read(Call(village, "Owner", monster), "patrolBleeding"),
                "a guard spots, shoots and wounds a " + form);
        }

        private static void VerifyCombatClips(FordVillage village)
        {
            var cueType = typeof(FordVillage).GetNestedType("CombatCue", BindingFlags.NonPublic);
            foreach (object cue in Enum.GetValues(cueType))
            {
                var clip = (AudioClip)Call(village, "MakeCombatClip", cue);
                try
                {
                    var pcm = new float[clip.samples];
                    Check(clip.GetData(pcm, 0) && pcm.All(float.IsFinite) && pcm.Max(Mathf.Abs) > .08f,
                        cue + " has an audible in-range combat waveform");
                }
                finally { UnityEngine.Object.Destroy(clip); }
            }
        }

        private static void CheckArc(FordVillage village, Vector2 from, Vector2 to, int zone)
        {
            if (!(bool)Call(village, "OpenSegment", from, to))
                throw new InvalidOperationException($"Closed patrol leg {zone}: {from} to {to}.");
        }

        private static Vector2 FindOccludedPoint(FordVillage village, object lane, Vector2 eye)
        {
            for (int y = -68; y <= 68; y += 4)
                for (int x = -68; x <= 68; x += 4)
                {
                    Vector2 target = eye + new Vector2(x, y);
                    if (Vector2.Distance(target, eye) <= 100 && (bool)Call(lane, "Contains", target) &&
                        (bool)Call(village, "CanStand", target) && !(bool)Call(village, "OpenSegment", eye, target))
                        return target;
                }
            throw new InvalidOperationException("Patrol test expected a nearby obstacle.");
        }

        private static MemoryStream Snapshot(FordVillage village, float time, Vector2? viewpoint)
        {
            var stream = new MemoryStream();
            using (var writer = new BinaryWriter(stream, System.Text.Encoding.UTF8, true))
                Call(village, "NetWritePatrols", writer, time, viewpoint);
            stream.Position = 0;
            return stream;
        }

        private static void VerifySnapshots(FordVillage village, object scout, float time)
        {
            Vector2 origin = Position(scout), shifted = origin + Vector2.right * 3;
            using var initial = Snapshot(village, time, origin);
            int nearCount = initial.GetBuffer()[0];
            Check(nearCount is > 0 and < 12 && initial.Length == 1 + nearCount * 8,
                "the patrol snapshot withholds far actors and uses eight bytes per visible guard");
            Write(scout, "position", shifted);
            SetEnum(scout, "phase", "Fire");
            Write(scout, "phaseAt", time + .05f);
            Write(scout, "shotPoint", shifted + Vector2.right * 34);
            using var update = Snapshot(village, time + .125f, origin);
            Check(update.Length == initial.Length + 4, "only fired bolts append a short visual endpoint");

            Call(village, "EndPatrols");
            using var before = new BinaryReader(initial);
            Call(village, "NetReadPatrols", before, time);
            scout = Guard(village, 4);
            Check(Position(scout) == origin, "the first visible server pose appears at the supplied point");
            using var after = new BinaryReader(update);
            Call(village, "NetReadPatrols", after, time + .125f);
            Call(village, "StepPatrolPresentation", time + .1875f, .04f);
            Check(Vector2.Distance(Position(scout), Vector2.Lerp(origin, shifted, .5f)) < .05f &&
                Phase(scout) == "Fire" && (Vector2)Read(scout, "shotPoint") == shifted + Vector2.right * 34,
                "guest pose interpolation preserves a firing guard and the bolt endpoint");
        }
    }
}
