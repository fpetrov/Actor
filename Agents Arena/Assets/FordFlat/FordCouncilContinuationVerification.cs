#if UNITY_EDITOR
using System;
using System.Collections;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Both sessions start from a freshly loaded playable village, independently of the main visual survey.
        public static IEnumerator VerifyCouncilContinuations(Action<string> report, Func<FordVillage, IEnumerator> photographScaffold)
        {
            string scene = SceneManager.GetActiveScene().path;
            for (int count = 1; count <= 2; count++)
            {
                var previous = UnityEngine.Object.FindAnyObjectByType<FordVillage>();
                EditorSceneManager.LoadSceneInPlayMode(scene, new LoadSceneParameters(LoadSceneMode.Single));
                FordVillage next = null;
                for (int i = 0; i < 180; i++)
                {
                    next = UnityEngine.Object.FindAnyObjectByType<FordVillage>();
                    if (next && next != previous && next.satchelReady) break;
                    yield return null;
                }
                if (!next || next == previous || !next.satchelReady) throw new InvalidOperationException("Clean village was not ready");
                var scenario = next.VerifyCouncilSession(count == 2, report, photographScaffold);
                while (scenario.MoveNext()) yield return null;
            }
        }

        private IEnumerator VerifyCouncilSession(bool pair, Action<string> report, Func<FordVillage, IEnumerator> photographScaffold)
        {
            void Check(bool pass, string label)
            {
                if (!pass) throw new InvalidOperationException(label);
                report((pair ? "Two travellers: " : "Solo traveller: ") + label);
            }
            void GoToBell()
            {
                timeOfDay = .65f;
                previousFeet = feet = localResident.at = CouncilBellDoor;
            }
            void NextEvening()
            {
                ResolveWatchDawn();
                councilReadyAt = Time.timeSinceLevelLoad;
                GoToBell();
            }

            if (pair) AddSecondTraveller();
            BeginWatch(false);
            GoToBell();
            var original = localResident;
            var partner = secondTraveller;
            var wolf = watchHunter;
            var witness = residents.Find(p => p != original && p != partner && p != wolf);
            var distant = residents.Find(p => p != original && p != partner && p != wolf && p != witness);
            wolf.at = witness.at = CouncilBellDoor;
            distant.at = CouncilBellDoor + Vector2.right * 240;
            RememberCouncilWitness(wolf, CouncilSight.Attack);
            Check(councilWitnesses[witness].suspect == null && !councilWitnesses.ContainsKey(distant),
                "A witness cannot name the person under an unfamiliar wolf's coat; distant residents hear no clue");
            RememberCouncilWitness(wolf, CouncilSight.Rune);
            Check(councilWitnesses[witness].suspect == wolf && councilWitnesses[witness].sight == CouncilSight.Rune,
                "A visible civilian at an altar is remembered by the neighbouring witness");
            RememberCouncilWitness(wolf, CouncilSight.Change);
            RememberCouncilWitness(wolf, CouncilSight.Attack);
            Check(councilWitnesses[witness].sight == CouncilSight.Attack,
                "A witness who saw the change can later recognise the attacker");

            float t = Time.timeSinceLevelLoad;
            var bag = Owner(original);
            bag.markEnd = t + 18;
            bag.shotReady = t + 4;
            var workshop = worksites[0];
            workshop.ready = t + 20;
            LayWatchSnare(CouncilBellDoor, original, t);
            SprinkleFlour(CouncilBellDoor, original, t);
            ShootBolt(original, wolf, t);
            Check(TryRingCouncil(), "A traveller can start a real council in the newly loaded watch");
            float cooldown = councilReadyAt;
            StepCouncil(RingSeconds + .01f);
            Check(CouncilSpeak("Спасибо") && CouncilLocalSeat.accusation == Abstain,
                "A neutral line of dialogue does not accuse anybody");
            if (pair)
            {
                Check(CouncilSwitchTraveller() && localResident == partner && councilCaller == original,
                    "Switching viewpoint preserves the identity of the bell caller");
                var named = SeatFor(witness);
                Check(CouncilSpeak(CouncilAccusationText(named)) && CouncilLocalSeat.accusation == named.number - 1,
                    "A deliberate public accusation belongs to its speaker");
                Check(CouncilSwitchTraveller() && localResident == original && CouncilLocalSeat.accusation == Abstain,
                    "The two villagers keep independent testimony");
            }
            for (int frame = 0; frame < 8; frame++) yield return null;
            StepCouncil(TalkSeconds + .01f);
            Check(councilPhase == CouncilPhase.Voting && !CouncilVote(CouncilLocalSeat.number - 1),
                "An open ballot refuses a vote against oneself");
            Check(CouncilVote(Abstain) && !CouncilVote(Abstain), "A traveller seals exactly one abstention");
            if (pair)
            {
                Check(CouncilSwitchTraveller() && CouncilLocalSeat.ballot == Uncast &&
                    CouncilVote(Abstain) && CouncilSwitchTraveller(), "A companion casts an independent ballot");
            }
            foreach (var seat in CouncilSeats) if (!seat.isTraveller) seat.ballot = Abstain;
            StepCouncil(VoteSeconds + .01f);
            Check(councilPhase == CouncilPhase.Verdict && CouncilCondemned == null, "A real unanimous abstention keeps the scaffold empty");
            float held = Time.timeSinceLevelLoad - councilBeganAt;
            StepCouncil(VerdictSeconds + .01f);
            Check(WatchRunning && !CouncilActive && timeOfDay == HuntStarts && councilExiles.Count == 0,
                "A council without exile resumes a full night with every villager alive");
            bool Shifted(float actual, float originalTime) => Mathf.Abs(actual - originalTime - held) < .01f;
            Check(held > 0 && Shifted(bag.markEnd, t + 18) && Shifted(bag.shotReady, t + 4) &&
                Shifted(workshop.ready, t + 20) && Shifted(watchSnares[0].laid, t) && Shifted(dustCircles[0].sown, t) &&
                Shifted(watchBolts[0].fired, t) && Mathf.Approximately(councilReadyAt, cooldown),
                "The meeting preserves the remaining mark, weapon, workbench, trap, dust and bolt lifetimes; the bell cooldown advances");

            NextEvening();
            Check(TryRingCouncil(), "A later evening admits another meeting");
            StepCouncil(RingSeconds + .01f);
            StepCouncil(TalkSeconds + .01f);
            var target = SeatFor(original);
            foreach (var seat in CouncilSeats) seat.ballot = seat == target ? Abstain : target.number - 1;
            StepCouncil(VoteSeconds + .01f);
            Check(CouncilCondemned == target, "The active traveller can receive the verdict");
            StepCouncil(VerdictSeconds + .01f);
            Check(ResidentFallen(original) && !ResidentCanAct(original) && !original.figure.enabled && WatchRunning,
                "The traveller's exile hides the living figure and prevents world interactions");
            if (pair)
            {
                Check(localResident == partner && secondTraveller == original && !CouncilSpectating,
                    "A surviving companion immediately receives control");
                NextEvening();
                Check(TryRingCouncil() && SeatFor(original) == null && !CouncilSwitchTraveller(),
                    "The survivor can call again and the exiled companion gets neither a seat nor a turn");
                StepCouncil(RingSeconds + .01f);
                StepCouncil(TalkSeconds + .01f);
                foreach (var seat in CouncilSeats) seat.ballot = Abstain;
                StepCouncil(VoteSeconds + .01f);
                StepCouncil(VerdictSeconds + .01f);
                Check(councilBays.Count == 1 && councilBays[0].bones, "A night of abstentions preserves the previous memorial without adding a bay");
                // Let every remaining council choose a civilian until the wolf reaches parity.
                int maximum = residents.Count - 2;
                for (int length = 2; length <= maximum; length++)
                {
                    NextEvening();
                    Check(TryRingCouncil(), $"A living traveller can convene the council for memorial {length}");
                    StepCouncil(RingSeconds + .01f);
                    StepCouncil(TalkSeconds + .01f);
                    var next = CouncilSeats.Find(s => s.person != localResident && s.person != wolf);
                    foreach (var seat in CouncilSeats) seat.ballot = seat == next ? Abstain : next.number - 1;
                    StepCouncil(VoteSeconds + .01f);
                    yield return null;
                    Check(councilBays.Count == length && enactedBay.exile == next.person && !enactedBay.bones &&
                        councilBays.TrueForAll(b => b.memory.enabled && b.memory.sprite && (b == enactedBay || b.bones)),
                        $"Memorial {length} appears alongside every older skeleton");
                    if (length == 4)
                        Check(councilBays[3].at.y < councilBays[0].at.y && councilBays[3].at.x == councilBays[0].at.x,
                            "The fourth occupied bay opens a second row behind the first");
                    if (length == maximum)
                    {
                        for (int frame = 0; frame < 75; frame++) yield return null;
                        var photo = photographScaffold(this);
                        while (photo.MoveNext()) yield return null;
                    }
                    StepCouncil(VerdictSeconds + .01f);
                }
                Check(vigil == Vigil.WolfWins && councilBays.Count == maximum,
                    $"The seven-person watch retains all {maximum} memorials when the wolf reaches parity");
            }
            else
            {
                var first = ObservedSurvivor();
                CycleCouncilObserver();
                var second = ObservedSurvivor();
                Check(CouncilSpectating && first != null && second != first && !ResidentFallen(second) &&
                    PartyCameraTarget(0) == second.at, "A solo outcast can spectate and cycle among living villagers");
                NextEvening();
                Check(!TryRingCouncil() && !CouncilVote(0), "A solo spectator cannot summon or vote in another council");
            }
        }
    }
}
#endif
