using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum CouncilPhase { None, Ringing, Discussion, Voting, Verdict, PatrolRinging, PatrolBriefing }

        private sealed class CouncilSeat
        {
            public Resident person;
            public string name, spoken;
            public int trade, likeness, number, ballot = Uncast, votes;
            public bool isTraveller, readyToVote;
            public float speechUntil;
            public int accusation = Abstain;
        }

        private enum CouncilSight { Rune, Change, Attack, UnknownWolf }

        private struct Witness
        {
            public Resident suspect;
            public CouncilSight sight;
        }

        private const int Uncast = -2, Abstain = -1;
        private const float BellOpens = .62f, BellCloses = .75f, BellCooldown = 90f;
        private const float BellReach = 32, MinimumVoteSeconds = 2;
        private const float RingSeconds = 3f, TalkSeconds = 120f, VoteSeconds = 18f, VerdictSeconds = 6f;
        private const float LegacyTalkSeconds = 23f;
        private float netTalkSeconds = TalkSeconds;
        private ushort councilDiscussionRevision;
        private int netCouncilReady, netCouncilVoters;
        private int CouncilReadyCount => NetGuest ? netCouncilReady : CountCouncilConfirmations(true);
        private int CouncilVoterCount => NetGuest ? netCouncilVoters : CountCouncilConfirmations(false);

        private int CountCouncilConfirmations(bool readyOnly)
        {
            int count = 0;
            foreach (var seat in CouncilSeats)
                if (CanConfirmCouncil(seat) && (!readyOnly || seat.readyToVote)) count++;
            return count;
        }
        private bool CanConfirmCouncil(CouncilSeat seat) =>
            seat != null && seat.isTraveller && !ResidentFallen(seat.person) && (!NetAuthority || NetIsHuman(seat.person));
        private bool CanConfirmLocalCouncil => councilPhase == CouncilPhase.Discussion &&
            CanConfirmCouncil(CouncilLocalSeat) && CouncilVoterCount > 0;
        private const float HuntStarts = .82f;
        private static readonly string[][] CouncilNames = {
            new[] { "Илья", "Фадей", "Тихон" }, new[] { "Лука", "Тимофей", "Емельян" },
            new[] { "Марта", "Дарья", "Алёна" }, new[] { "Савва", "Матвей", "Лавр" },
            new[] { "Прохор", "Фрол", "Мирон" }, new[] { "Глеб", "Кузьма", "Данила" }
        };
        private static readonly string[] CouncilAlibis = {
            "У двора ещё осталось масло.", "Печь остыла перед первым звоном.",
            "Повязки у меня в сумке.", "Вода у мельницы сегодня поднялась.",
            "На верхней площадке было тихо.", "Я вернулся с переправы к сумеркам."
        };

        private readonly System.Random ordinaryCouncilRandom = new();
        private System.Random councilRandom => study?.Get(Draw.Council) ?? ordinaryCouncilRandom;
        private readonly List<CouncilSeat> CouncilSeats = new();
        private readonly Dictionary<Resident, Witness> councilWitnesses = new();
        private readonly HashSet<Resident> councilExiles = new();
        private CouncilPhase councilPhase;
        private CouncilSeat CouncilCondemned;
        private Resident councilCaller;
        private int councilLastDay, councilSpeaker, councilBallot;
        private int councilDawns, spectatorIndex;
        private float councilTime, councilReadyAt, councilBeganAt;
        private bool councilTied;
        private bool CouncilActive => councilPhase != CouncilPhase.None;
        private float CouncilElapsed => councilTime;
        private float CouncilRemaining => Mathf.Max(0, CouncilPhaseLength - councilTime);
        private float CouncilPhaseLength => councilPhase switch {
            CouncilPhase.Ringing => RingSeconds, CouncilPhase.Discussion => NetGuest ? netTalkSeconds : TalkSeconds,
            CouncilPhase.Voting => VoteSeconds, CouncilPhase.Verdict => VerdictSeconds,
            CouncilPhase.PatrolRinging => RingSeconds, CouncilPhase.PatrolBriefing => PatrolBriefingSeconds, _ => 0
        };
        private int CouncilDay => 1 + councilDawns;
        private bool CouncilBellOpen => WatchRunning && !CouncilActive && councilLastDay != watchDay &&
            Time.timeSinceLevelLoad >= councilReadyAt && timeOfDay >= BellOpens && timeOfDay < BellCloses;
        private float CouncilBellProgress => CouncilBellOpen ? 1 : !WatchRunning || councilLastDay == watchDay ||
            timeOfDay < WatchDawn || timeOfDay >= BellCloses ? 0 : Mathf.InverseLerp(WatchStart, BellOpens, timeOfDay);
        private Vector2 CouncilBellDoor
        {
            get
            {
                foreach (var site in worksites) if (site.trade == 4) return site.door;
                return Vector2.negativeInfinity;
            }
        }
        private bool CouncilBellNear => (CouncilBellDoor - feet).sqrMagnitude <= BellReach * BellReach;
        private bool CouncilCanRing => CouncilBellOpen && CouncilBellNear && ResidentCanAct(localResident) &&
            !ChangingShape && !wolfForm && !CraftOpen;
        private string CouncilBellHint => !WatchRunning ? WatchFinished ? "Дозор окончен" : "F3 · начать дозор" :
            councilLastDay == watchDay ? "Следующий звон — завтра" : timeOfDay < WatchDawn || timeOfDay >= BellCloses ?
            "Колокол умолкает до вечера" : !CouncilBellOpen ? "Звон откроется к вечеру" :
            !ResidentCanAct(localResident) ? "Нужен здоровый звонарь" : CouncilBellNear ? "C · созвать сход" : "Сход открыт · к звоннице";

        private CouncilSeat CouncilLocalSeat => SeatFor(localResident);
        private CouncilSeat SeatFor(Resident person)
        {
            foreach (var seat in CouncilSeats) if (seat.person == person) return seat;
            return null;
        }

        private void ResetCouncil()
        {
            CloseVoicePage();
            ClearVoiceLabels();
            ears.Clear();
            ResetPatrolNight();
            councilPhase = CouncilPhase.None;
            councilLastDay = councilDawns = 0;
            councilDiscussionRevision = 0;
            netCouncilReady = netCouncilVoters = 0;
            councilTime = councilReadyAt = 0;
            councilExiles.Clear();
            councilWitnesses.Clear();
            CouncilSeats.Clear();
            CouncilCondemned = null;
            councilCaller = null;
            spectatorIndex = 0;
        }

        private int CouncilTrade(Resident person)
        {
            if (net && NetIsHuman(person)) return NetActorTrade(person);
            if (person == localResident) return profession;
            if (person == secondTraveller) return otherPose.job;
            var role = person == watchHunter ? hunterCivilian : person.role;
            return Mathf.Clamp(Array.IndexOf(Professions, role.name), 0, TradeNames.Length - 1);
        }

        private bool TryRingCouncil()
        {
            if (!CouncilCanRing) return false;
            if (NetGuest) { NetSendCommand(NetRing); return true; }
            CouncilSeats.Clear();
            var tradeCount = new int[TradeNames.Length];
            foreach (var person in residents)
            {
                int trade = CouncilTrade(person);
                int nth = tradeCount[trade]++;
                if (ResidentFallen(person)) continue;
                string name = VillageName(person, trade, nth);
                int peer=net ? NetPeerOf(person) : 0;
                CouncilSeats.Add(new CouncilSeat { person = person, trade = trade, name = name, likeness = nth % CouncilPortraitRows,
                    number = CouncilSeats.Count + 1, isTraveller = net ? peer>0 : person == localResident || person == secondTraveller });
            }
            if (CouncilSeats.Count < 2) { CouncilSeats.Clear(); return false; }
            councilCaller = localResident;
            councilLastDay = watchDay;
            councilBeganAt = Time.timeSinceLevelLoad;
            councilReadyAt = councilBeganAt + BellCooldown;
            CouncilCondemned = null;
            councilTied = false;
            councilPhase = CouncilPhase.Ringing;
            councilTime = 0;
            action = library[Professions[profession]].Find("Work");
            actionStart = Time.timeSinceLevelLoad;
            return true;
        }

        private void StepCouncil(float dt)
        {
            if (!CouncilActive || dt < 0) return;
            councilTime += dt;
            switch (councilPhase)
            {
                case CouncilPhase.PatrolRinging:
                    if (councilTime >= RingSeconds) BeginPatrolBriefing();
                    break;
                case CouncilPhase.PatrolBriefing:
                    if (councilTime >= PatrolBriefingSeconds) ReleasePatrolNight();
                    break;
                case CouncilPhase.Ringing:
                    if (councilTime < RingSeconds) return;
                    action = null;
                    // The night sky belongs to the council. The hunting clock starts after the verdict.
                    timeOfDay = HuntStarts;
                    councilSpeaker = councilBallot = 0;
                    councilDiscussionRevision = 0;
                    councilPhase = CouncilPhase.Discussion;
                    councilTime = 0;
                    var guests = new List<Resident>(CouncilSeats.Count);
                    foreach (var seat in CouncilSeats) guests.Add(seat.person);
                    BeginCouncilClearing(guests);
                    break;
                case CouncilPhase.Discussion:
                    while (councilSpeaker < CouncilSeats.Count &&
                           councilTime >= 1 + councilSpeaker * (TalkSeconds - 4) / CouncilSeats.Count)
                    {
                        var speaker = CouncilSeats[councilSpeaker++];
                        if (!speaker.isTraveller) SpeakAtFire(speaker);
                    }
                    if (councilTime >= TalkSeconds || EveryoneReadyToVote())
                    {
                        councilPhase = CouncilPhase.Voting;
                        councilTime = 0;
                    }
                    break;
                case CouncilPhase.Voting:
                    while (councilBallot < CouncilSeats.Count && councilTime >= 1 + councilBallot * 1.05f)
                    {
                        var voter = CouncilSeats[councilBallot++];
                        if (!voter.isTraveller && voter.ballot == Uncast) voter.ballot = ChooseBallot(voter);
                    }
                    if (councilTime >= VoteSeconds || councilTime >= MinimumVoteSeconds && AllCouncilVotesCast()) StartVerdict();
                    break;
                case CouncilPhase.Verdict:
                    if (councilTime >= VerdictSeconds) CloseCouncil();
                    break;
            }
        }

        private bool EveryoneReadyToVote()
        {
            bool any = false;
            foreach (var seat in CouncilSeats)
            {
                if (!CanConfirmCouncil(seat)) continue;
                if (!seat.readyToVote) return false;
                any = true;
            }
            return any;
        }

        private bool SetCouncilReady(bool ready, ushort revision)
        {
            if (!CanConfirmLocalCouncil || revision != councilDiscussionRevision) return false;
            if (NetGuest)
                NetSendCommand(NetCouncilReady, w => { w.Write(ready); w.Write(revision); });
            else
                CouncilLocalSeat.readyToVote = ready;
            return true;
        }

        private bool AllCouncilVotesCast()
        {
            foreach (var seat in CouncilSeats) if (seat.ballot == Uncast) return false;
            return true;
        }

        private bool CouncilVote(int seatIndex)
        {
            var voter = CouncilLocalSeat;
            if (councilPhase != CouncilPhase.Voting || voter == null || voter.ballot != Uncast ||
                seatIndex < Abstain || seatIndex >= CouncilSeats.Count || seatIndex == voter.number - 1) return false;
            if (NetGuest) { NetSendCommand(NetVote,w=>w.Write((sbyte)seatIndex)); return true; }
            voter.ballot = seatIndex;
            return true;
        }

        private bool CouncilSwitchTraveller()
        {
            if (!CouncilActive || secondTraveller == null || SeatFor(secondTraveller) == null) return false;
            ChangeTraveller();
            previousFeet = feet;
            trackedPose = null;
            return true;
        }

        private static string CouncilAccusationText(CouncilSeat seat) => "Под подозрением — " + seat.name;

        private bool CouncilSpeak(string text)
        {
            var seat = CouncilLocalSeat;
            if (!MeetingsHeard || councilPhase != CouncilPhase.Discussion || seat == null ||
                !Listening(localResident) || !ValidSpeech(text, MeetingLetters) ||
                Time.timeSinceLevelLoad < seat.speechUntil - MeetingOverlap) return false;
            string words = text.Trim();
            if (NetGuest) { SendSpeech(Voice.Council, 0, words); return true; }
            foreach (var candidate in CouncilSeats)
            {
                if (seat == candidate) continue;
                if (words.Equals(CouncilAccusationText(candidate), StringComparison.OrdinalIgnoreCase))
                    seat.accusation = candidate.number - 1;
            }
            SayToCouncil(seat, words);
            return true;
        }

        private void SayToCouncil(CouncilSeat seat, string words)
        {
            if (!MeetingsHeard || councilPhase != CouncilPhase.Discussion) return;
            if (seat.isTraveller)
            {
                councilDiscussionRevision++;
                foreach (var listener in CouncilSeats) listener.readyToVote = false;
            }
            seat.spoken = words;
            seat.speechUntil = Time.timeSinceLevelLoad + MeetingDisplaySeconds;
            HearAtFire(seat, words);
        }

        // Only neighbours with a clear view remember an act. Villagers never consult the hidden role to accuse someone.
        private void RememberCouncilWitness(Resident suspect, CouncilSight sight)
        {
            if (!WatchRunning || CouncilActive || suspect == null) return;
            Vector2 where = suspect == localResident ? feet : suspect.at;
            float radius = sight == CouncilSight.Attack ? 96 : 76;
            foreach (var observer in residents)
            {
                if (observer == suspect || ResidentFallen(observer) || (observer.at - where).sqrMagnitude > radius * radius ||
                    !OpenSegment(observer.at, where)) continue;
                bool known = councilWitnesses.TryGetValue(observer, out var old);
                bool sawChange = known && old.suspect == suspect && old.sight is CouncilSight.Change or CouncilSight.Attack;
                if (sight == CouncilSight.Attack && !sawChange)
                {
                    // Seeing a wolf is not enough to recognise its civilian identity.
                    if (!known) councilWitnesses[observer] = new Witness { sight = CouncilSight.UnknownWolf };
                    RememberSight(observer, CouncilSight.UnknownWolf, null);
                    continue;
                }
                if (sight == CouncilSight.Rune && sawChange) continue;
                councilWitnesses[observer] = new Witness { suspect = suspect, sight = sight };
                RememberSight(observer, sight, suspect);
            }
        }

        private void SpeakAtFire(CouncilSeat speaker)
        {
            if (councilWitnesses.TryGetValue(speaker.person, out var witness))
            {
                if (witness.sight == CouncilSight.UnknownWolf)
                {
                    SayToCouncil(speaker, "Я видел шерсть в темноте. Лица не разглядел.");
                    return;
                }
                var seen = SeatFor(witness.suspect);
                if (seen != null && seen != speaker)
                {
                    speaker.accusation = seen.number - 1;
                    string clue = witness.sight switch {
                        CouncilSight.Attack => " — я узнал этого волка у места нападения.",
                        CouncilSight.Change => " — я видел, как проступили клыки!",
                        _ => " — я видел руну в руках у алтаря."
                    };
                    SayToCouncil(speaker, seen.name + clue);
                    return;
                }
            }
            // The wolf may bluff using a public name, independently of anybody else's evidence.
            if (speaker.person == watchHunter && councilRandom.Next(3) != 0)
            {
                int candidate = councilRandom.Next(CouncilSeats.Count - 1);
                if (candidate >= speaker.number - 1) candidate++;
                speaker.accusation = candidate;
                SayToCouncil(speaker, "А где был " + CouncilSeats[candidate].name + " перед звоном?");
                return;
            }
            SayToCouncil(speaker, CouncilAlibis[speaker.trade]);
        }

        private int ChooseBallot(CouncilSeat voter)
        {
            if (voter.accusation >= 0) return voter.accusation;
            if (!MeetingsHeard) return Abstain;
            // Each distinct speaker supplies one piece of hearsay. Repeating a line cannot create extra evidence.
            var hearsay = new int[CouncilSeats.Count];
            foreach (var speaker in CouncilSeats)
                if (speaker.accusation >= 0 && speaker.accusation != voter.number - 1) hearsay[speaker.accusation]++;
            int chosen = Abstain, strongest = 0, ties = 0;
            for (int i = 0; i < hearsay.Length; i++)
            {
                int strength = hearsay[i];
                if (strength == 0 || strength < strongest) continue;
                if (strength > strongest) { strongest = strength; ties = 0; }
                if (councilRandom.Next(++ties) == 0) chosen = i;
            }
            return strongest >= 2 || strongest == 1 && councilRandom.Next(2) == 0 ? chosen : Abstain;
        }

        private void StartVerdict()
        {
            CouncilCondemned = CountCouncilBallots(CouncilSeats, councilRandom, out councilTied);
            councilPhase = CouncilPhase.Verdict;
            councilTime = 0;
            if (CouncilCondemned != null)
            {
                Resident keeper = null;
                float nearest = float.PositiveInfinity;
                Vector2 approach = CouncilLeverApproach;
                foreach (var seat in CouncilSeats)
                {
                    if (seat == CouncilCondemned) continue;
                    float distance = (CouncilSeatPosition(seat.person) - approach).sqrMagnitude;
                    if (IsWoundedResident(seat.person)) distance += 1e7f;
                    if (distance >= nearest) continue;
                    nearest = distance;
                    keeper = seat.person;
                }
                StageCouncilExile(CouncilCondemned.person, keeper, CouncilDay);
            }
        }

        private static CouncilSeat CountCouncilBallots(List<CouncilSeat> seats, System.Random lots, out bool tie)
        {
            int abstentions = 0;
            foreach (var seat in seats) seat.votes = 0;
            foreach (var seat in seats)
            {
                if (seat.ballot == Uncast) seat.ballot = Abstain;
                if (seat.ballot == Abstain) abstentions++;
                else seats[seat.ballot].votes++;
            }
            var leaders = new List<CouncilSeat>();
            int highest = 0;
            foreach (var seat in seats)
            {
                if (seat.votes <= abstentions || seat.votes < highest) continue;
                if (seat.votes > highest) { leaders.Clear(); highest = seat.votes; }
                leaders.Add(seat);
            }
            tie = leaders.Count > 1;
            return leaders.Count == 0 ? null : leaders[lots.Next(leaders.Count)];
        }

        private void ResumeVillageTimers()
        {
            // Item, profession and AI clocks are absolute scene seconds. Retain exactly
            // the outstanding time at the first peal; already-expired effects stay expired.
            float held = Mathf.Max(0, Time.timeSinceLevelLoad - councilBeganAt);
            void Delay(ref float deadline)
            {
                if (deadline > councilBeganAt) deadline += held;
            }
            foreach (var pocket in pocketOwners.Values)
            {
                Delay(ref pocket.nextErrand);
                Delay(ref pocket.markEnd);
                Delay(ref pocket.snareEnd);
                Delay(ref pocket.fedEnd);
                Delay(ref pocket.shotReady);
                Delay(ref pocket.lungeReady);
                if (pocket.wounded) pocket.hurtAt += held;
            }
            foreach (var snare in watchSnares)
            {
                snare.laid += held;
                if (snare.sprung >= 0) snare.sprung += held;
            }
            foreach (var print in hearthPrints) print.born += held;
            foreach (var dust in dustCircles) dust.sown += held;
            foreach (var bolt in watchBolts) bolt.fired += held;
            foreach (var site in worksites) Delay(ref site.ready);
            Delay(ref bellUntil);
            Delay(ref hunterStrike);
            Delay(ref hunterRepath);
        }

        private void CloseCouncil()
        {
            FinishCouncilClearing();
            ResumeVillageTimers();
            councilCaller = null;
            councilPhase = CouncilPhase.None;
            councilTime = 0;
            timeOfDay = HuntStarts;
            if (CouncilCondemned == null)
            {
                TellRunes("Никого не изгнали · начинается охота", Time.timeSinceLevelLoad);
                return;
            }

            var exile = CouncilCondemned.person;
            councilExiles.Add(exile);
            var pocket = Owner(exile);
            pocket.bag.Stow();
            pocket.wounded = pocket.patrolBleeding = false; pocket.lost = true;
            PlayCombat(CombatCue.Death, exile.at);
            exile.figure.enabled = exile.breath.enabled = false;
            if (pocket.hand) pocket.hand.enabled = false;
            SwitchFromFallenTraveller();
            if (exile == (rivalTraveller ?? watchHunter))
                EndWatch(Vigil.VillageWins, "На сходе изгнали монстра");
            else
            {
                CheckWatchAfterLoss();
                if (WatchRunning)
                    TellRunes(CouncilCondemned.name + " изгнан со схода · начинается охота", Time.timeSinceLevelLoad);
            }
        }

        private void CouncilDawn()
        {
            councilDawns++;
            AgeCouncilEffigies(CouncilDay);
            // First-hand testimony remains useful the following evening, including attacks during the intervening night.
        }

        private bool WatchSpectating => ResidentFallen(localResident);
        private Resident ObservedSurvivor()
        {
            for (int i = 0; i < residents.Count; i++)
            {
                var person = residents[(spectatorIndex + i) % residents.Count];
                if (!ResidentFallen(person)) return person;
            }
            return null;
        }

        private void CycleCouncilObserver()
        {
            var current = ObservedSurvivor();
            spectatorIndex = (residents.IndexOf(current) + 1) % residents.Count;
        }
    }
}
