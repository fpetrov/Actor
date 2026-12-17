using System.Linq;
using UnityEngine;
using VA = Actor.Protocol.Vigil.V1;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private string VigilPhase => WatchFinished ? "ended" : !WatchRunning ? "lobby" : councilPhase switch
        {
            CouncilPhase.Ringing => "ringing", CouncilPhase.Discussion => "discussion",
            CouncilPhase.Voting => "voting", CouncilPhase.Verdict => "verdict",
            CouncilPhase.PatrolRinging => "patrol_ringing", CouncilPhase.PatrolBriefing => "patrol_briefing",
            _ => MoonIsUp ? "night" : "day"
        };

        private VA.Stamp VigilStamp() => new()
        {
            Round = netRound, Day = watchDay, Phase = VigilPhase, Revision = netSnapshotSequence
        };

        private static VA.Point Pixel(Vector2 point) => new() {X = point.x, Y = point.y};
        private static string VigilItem(FordItem item) => item == FordItem.None ? "" : item.ToString();

        private VA.WatchObservation VigilWatch()
        {
            float now = Time.timeSinceLevelLoad;
            var owner = Owner(localResident);
            var value = new VA.WatchObservation
            {
                Stamp = VigilStamp(), Clock = timeOfDay, PhaseSecondsLeft = CouncilActive ? CouncilRemaining : 0,
                PhaseDurationSeconds = CouncilActive ? CouncilPhaseLength : 0,
                Result = vigil == Vigil.VillageWins ? "village" : vigil == Vigil.WolfWins ? "monster" : "",
                ResultText = WatchFinished ? watchResult ?? "" : "",
                Players = net.Peers.Length, Host = net.OwnerPeer == net.LocalPeer,
                Works = watchJobs, MonsterRemovalRequired = true,
                BellOpen = CouncilBellOpen, BridgeMended = bridgeMended,
                Role = vigil == Vigil.Free ? "unassigned" : !carriesWolfMark ? "villager" :
                    vampireNight ? "vampire" : "werewolf",
                Trade = profession, Position = Pixel(feet), Coins = owner.coins, Selected = ActiveSlot + 1,
                Runes = runeCount, Transformed = wolfForm, Changing = ChangingShape,
                Wounded = owner.wounded, Bleeding = owner.patrolBleeding, Out = owner.lost,
                CanMove = CanWalkVigil, Restrained = NetLeft(owner.snareEnd, now),
                Fed = NetLeft(owner.fedEnd, now), Dazzled = NetLeft(owner.dazzledUntil, now),
                FlightRemaining = NetLeft(owner.flightUntil, now), FlightCooldown = NetLeft(owner.flightReady, now),
                LungeCooldown = NetLeft(owner.lungeReady, now), ItemCooldown = NetLeft(owner.shotReady, now),
                Notice = messageUntil > now ? runeMessage ?? "" : "",
                Weather = timeOfDay >= .72f || timeOfDay < .28f ? nightWeather.ToString() : "",
                Marked = NetLeft(owner.markEnd, now), RouteRemaining = VigilRouteRemaining()
            };
            for (int i = 0; i < FordSatchel.Size; i++)
                if (CountAt(i) > 0) value.Inventory.Add(new VA.Pocket
                    {Slot = i + 1, Item = VigilItem(ItemAt(i)), Count = CountAt(i)});
            AddVigilActions(value.Available);
            if (WatchRunning && !owner.lost) value.Earshot = VigilEarshot(now);
            return value;
        }

        // A transformed resident gets a separate handle. Do not expose their
        // network peer, private mark, pocket owner, trade or humanoid handle.
        private const int BeastHandle = 10000;
        private int VigilHandle(Resident person) =>
            NetActorWolf(person) || NetMorphing(person) ? BeastHandle : NetResidentId(person);

        private bool VigilVisible(Resident person) => person != null && person != localResident &&
            !ResidentFallen(localResident) && netInSight.Contains(person) && !councilExiles.Contains(person) &&
            NetInRange(feet, person.at) && !CouncilActive;

        private bool VigilTarget(Resident person) => VigilVisible(person) &&
            UseRadius(Bag.Equipped) > 0 && IsValidFocus(person, UseRadius(Bag.Equipped), Bag.Equipped);

        private VA.NearbyObservation VigilNearby()
        {
            var value = new VA.NearbyObservation {Stamp = VigilStamp()};
            if (CouncilActive || ResidentFallen(localResident) || WatchFinished) return value;
            float now = Time.timeSinceLevelLoad;
            bool address = OutsideReady;
            foreach (var person in residents.Where(VigilVisible).OrderBy(p => (p.at - feet).sqrMagnitude))
            {
                if (value.People.Count >= 24) { value.Partial = true; break; }
                var owner = Owner(person);
                int handle = VigilHandle(person);
                var personView = new VA.Person
                {
                    Ref = handle, At = Pixel(person.at),
                    Appearance = handle == BeastHandle ? NetMorphing(person) ? "changing" : MonsterDrawingName :
                        Professions[NetActorTrade(person)],
                    Wounded = owner.wounded, Bleeding = owner.patrolBleeding,
                    Restrained = IsSnaredResident(person), InHand = VigilItem(owner.bag.Equipped),
                    Targetable = VigilUsableOn(person), Moving = NetResidentMoving(person),
                    Flying = IsBatFlying(person), Dazzled = owner.dazzledUntil > now
                };
                if (address && handle != BeastHandle && NetIsHuman(person))
                    foreach (var mode in StreetVoices)
                        if (MaySpeakOutside(mode) && CanDirect(mode, person))
                            personView.Addressable.Add(VoiceCode(mode));
                value.People.Add(personView);
            }
            void Add(string kind, Vector2 at, int index = 0, FordItem item = FordItem.None, int quantity = 0)
            {
                if (value.Sites.Count >= 44) { value.Partial = true; return; }
                value.Sites.Add(new VA.Site
                    {Kind = kind, At = Pixel(at), Index = index, Item = VigilItem(item), Quantity = quantity});
            }
            // The marked player's client is sent the rune compass. Other seats
            // only see charged stones within the normal interest radius.
            for (int i = 0; i < stones.Count; i++)
                if (stones[i].phase == StonePhase.Charged &&
                    (carriesWolfMark || NetInRange(feet, wildMap.sites[i].Point)))
                    Add("rune", wildMap.sites[i].Point);
            if (carriesWolfMark && vampireNight)
                for (int i = 0; i < roosts.Length; i++)
                    if (roostOpen[i]) Add("roost", roosts[i], i);
            foreach (var guard in patrols)
                if (NetInRange(feet, guard.position)) Add("patrol", guard.position);
            for (int i = 0; i < villageSalvage.Length; i++)
            {
                var cache = villageSalvage[i];
                if (cache == null || cache.site < 0 || cache.emptied) continue;
                Vector2 point = SalvageSites[i][cache.site];
                if (NetInRange(feet, point)) Add("cache", point);
            }
            foreach (var item in looseItems.Where(i => NetInRange(feet, i.at)).OrderBy(i => (i.at - feet).sqrMagnitude))
                Add("pickup", item.at, 0, item.kind, item.count);
            foreach (var trap in watchSnares)
                if (trap.sprung < 0 && NetInRange(feet, trap.at)) Add("snare", trap.at);
            foreach (var fire in torches.Where(t => NetInRange(feet, t.position))
                         .OrderBy(t => ((Vector2)t.position - feet).sqrMagnitude).Take(5))
                Add(fire.lit ? "fire" : "torch", fire.position);
            foreach (var print in hearthPrints.Where(p => (p.kind != FordItem.None || CanSeeScent(localResident))
                         && NetInRange(feet, p.at) && now - p.born <= TrackLife(p.kind))
                         .OrderByDescending(p => p.born).Take(6))
                Add(print.paw ? "paw" : "footprint", print.at, 0, print.kind);
            return value;
        }

        private VA.WorkObservation VigilWork()
        {
            var value = new VA.WorkObservation {Stamp = VigilStamp()};
            if (WatchFinished || CouncilActive || ResidentFallen(localResident)) return value;
            value.Belfry = Pixel(CouncilBellDoor);
            if (marketReady)
            {
                value.Shop = Pixel(witchKeeper.counter);
                value.Engineer = Pixel(engineerKeeper.counter);
            }
            if (workTarget != null)
            {
                value.Workshop = Pixel(workTarget.door);
                value.WorkshopCooldown = NetLeft(workTarget.ready, craftTime);
                value.WorkshopOrders = workTarget.orders;
            }
            if (CraftOpen) value.Puzzle = VigilPuzzle();
            if (netBellKnown && netBellClue != 0 && bellUntil > craftTime)
                value.BellClue = new VA.Site {Kind = netBellClue == 1 ? "wounded" : "rune", At = Pixel(netBellPoint)};
            var card = LocalVillageJob;
            if (card != null && card.trade == profession)
            {
                var stop = StopFor(card);
                var order = OrderFor(card);
                value.Order = new VA.FieldOrder
                {
                    Offer = card.offer, Stage = card.stage, CompletedToday = card.completedToday,
                    Action = stop.work.ToString(), Supply = VigilItem(stop.item), Instruction = stop.note,
                    Measuring = card.readyAt > 0, SecondsLeft = NetLeft(card.readyAt, Time.timeSinceLevelLoad),
                    Title = order.title, Reward = VigilItem(order.reward), Coins = order.wage
                };
                if (card.completedToday < DailyOrderLimit) value.Order.Destination = Pixel(JobWaypoint(stop));
            }
            return value;
        }

        private VA.Puzzle VigilPuzzle()
        {
            var value = new VA.Puzzle
            {
                Stage = work.stage, Choice = work.choice, Help = work.workHelp,
                Hint = work.hintUntil > work.workAge ? work.workHint ?? "" : ""
            };
            switch (work.bench.trade)
            {
                case 0: value.Gauge = work.measure; value.Target = work.oilMark; break;
                case 1:
                    value.Shown.Add(work.pattern.Take(work.cutLength));
                    value.Placed.Add(work.cut.Take(work.cutCount));
                    break;
                case 2: value.Shown.Add(work.herbWanted); value.Placed.Add(work.herbIn); break;
                case 3: value.Gauge = work.millGate; value.Target = MillStream; value.Progress = work.grist; break;
                case 4:
                    // The pattern is in the network packet for rendering. A
                    // player hears one note at a time and may request a replay.
                    value.Listening = work.workAge - work.replayFrom < work.cutLength * .58f + .2f;
                    int note = ListeningNote;
                    if (note >= 0) { value.PlayingNote = work.pattern[note] + 1; value.NoteIndex = note; }
                    break;
                case 5:
                    value.Alternate = work.timberBow;
                    for (int i = 0; i < 4; i++)
                    {
                        value.Shown.Add(work.mortise[(i + work.pattern[work.stage]) % 4]);
                        value.Placed.Add(work.mortise[(i + work.choice) % 4]);
                    }
                    break;
            }
            return value;
        }

        private VA.CouncilObservation VigilCouncil()
        {
            var value = new VA.CouncilObservation {Stamp = VigilStamp()};
            if (!CouncilActive || PatrolCeremony || ResidentFallen(localResident)) return value;
            var me = CouncilLocalSeat;
            if (me == null) return value;
            value.Self = me.number;
            value.CalledBySelf = localResident != null && councilCaller == localResident;
            if (councilPhase == CouncilPhase.Discussion)
            {
                value.ReadyToVote = me.readyToVote;
                value.ReadyCount = CouncilReadyCount;
                value.ReadyTotal = CouncilVoterCount;
            }
            value.Voted = me.ballot != Uncast;
            value.OwnChoice = value.Voted ? me.ballot + 1 : 0;
            float now = Time.timeSinceLevelLoad;
            value.SpeechCooldown = NetLeft(me.speechUntil - MeetingOverlap, now);
            bool verdict = councilPhase == CouncilPhase.Verdict;
            if (verdict) { value.Condemned = CouncilCondemned?.number ?? 0; value.Tied = councilTied; }
            foreach (var seat in CouncilSeats)
                value.Seats.Add(new VA.Seat
                {
                    Number = seat.number, Name = seat.name ?? "", Trade = Professions[seat.trade],
                    PersonRef = NetResidentId(seat.person),
                    Words = seat.speechUntil > now ? seat.spoken ?? "" : "",
                    Votes = verdict ? seat.votes : 0
                });
            return value;
        }
    }
}
