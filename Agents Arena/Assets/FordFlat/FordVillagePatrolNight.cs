using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const float PatrolDusk = .73f, PatrolBriefingSeconds = 8f;
        private const double PatrolNightChance = .24;
        private int patrolRolledDay, patrolNightSeed;
        private readonly List<Resident> patrolGuests = new();
        private SpriteRenderer patrolBellRinger;
        private Resident patrolRingingPerson;
        private bool patrolRingerWasVisible;

        private bool PatrolCeremony => councilPhase == CouncilPhase.PatrolRinging ||
            councilPhase == CouncilPhase.PatrolBriefing;
        private bool BellCutscene => councilPhase == CouncilPhase.Ringing ||
            councilPhase == CouncilPhase.PatrolRinging;

        private void ResetPatrolNight()
        {
            patrolRolledDay = 0;
            RestorePatrolRinger();
            patrolGuests.Clear();
            EndPatrols();
        }

        private void ConsiderPatrolNight(float now)
        {
            if (!WatchRunning || CouncilActive || patrolRolledDay == watchDay ||
                timeOfDay < PatrolDusk || timeOfDay > HuntStarts + .004f) return;
            patrolRolledDay = watchDay;
            var patrol = study?.Get(Draw.Patrol, watchDay) ?? councilRandom;
            if (patrol.NextDouble() < PatrolNightChance) RingPatrolBell(patrol.Next(), now);
        }

        private void RingPatrolBell(int seed, float now)
        {
            if (!WatchRunning || CouncilActive) return;
            patrolRolledDay = watchDay;
            patrolNightSeed = seed;
            CouncilSeats.Clear();
            CouncilCondemned = null;
            councilCaller = null;
            float nearest = float.PositiveInfinity;
            foreach (var person in residents)
            {
                if (ResidentFallen(person) || IsIncapacitated(person)) continue;
                int trade = CouncilTrade(person);
                CouncilSeats.Add(new CouncilSeat {
                    person = person, trade = trade, name = TradeNames[trade],
                    number = CouncilSeats.Count + 1, ballot = Uncast
                });
                float distance = (person.at - CouncilBellDoor).sqrMagnitude;
                if (person == watchHunter || person == rivalTraveller || distance >= nearest) continue;
                councilCaller = person;
                nearest = distance;
            }

            councilBeganAt = now;
            councilTime = 0;
            councilPhase = CouncilPhase.PatrolRinging;
            CloseMarket();
            CloseCouncilDraft();
            netNextState = 0;
        }

        private void BeginPatrolBriefing()
        {
            RestorePatrolRinger();
            timeOfDay = HuntStarts;
            councilPhase = CouncilPhase.PatrolBriefing;
            councilTime = 0;
            patrolGuests.Clear();
            foreach (var seat in CouncilSeats) patrolGuests.Add(seat.person);
            BeginCouncilClearing(patrolGuests);
            netNextState = 0;
        }

        private void ReleasePatrolNight()
        {
            foreach (var actor in councilActors)
            {
                var person = actor.person;
                person.at = PatrolReleaseGround(actor.seat);
                var owner = Owner(person);
                owner.lastStep = owner.destination = person.at;
                person.waitAtFire = 0;
                if (person == localResident) feet = previousFeet = person.at;
                if (person == watchHunter) hunterPath.Clear();
                PoseFigure(person.figure, person.at);
            }
            FinishCouncilClearing();
            ResumeVillageTimers();
            CouncilSeats.Clear();
            patrolGuests.Clear();
            councilCaller = null;
            councilTime = 0;
            councilPhase = CouncilPhase.None;
            StartPatrols(patrolNightSeed, Time.timeSinceLevelLoad);
            netNextState = 0;
            ItemNotice("Дружина разошлась по дорогам · держитесь вне света дозорных");
        }

        private Vector2 PatrolReleaseGround(Vector2 seat)
        {
            if (CanStand(seat)) return seat;
            var outward = (seat - councilFireAt).normalized;
            for (int radius = 4; radius <= 44; radius += 4)
                for (int i = 0; i < 8; i++)
                {
                    var direction = (Vector2)(Quaternion.Euler(0, 0, 45 * i) * (Vector3)outward);
                    Vector2 at = seat + direction * radius;
                    if (CanStand(at)) return at;
                }
            return seat;
        }

        private void DrawPatrolRinger(float age)
        {
            if (netHeadlessWorld) return;
            if (councilPhase != CouncilPhase.PatrolRinging)
            {
                RestorePatrolRinger();
                return;
            }
            Vector2 door = CouncilBellDoor;
            if (!float.IsFinite(door.x)) return;
            // The ringer and the bell share one close-up, then the village gathers at the fire.
            cameraFocus = door + FromScreen(Vector2.up * 13);
            villageCamera.transform.position = World(cameraFocus) + Vector3.back * 10;
            var work = library["BellKeeper"].Find("Work");
            if (!patrolBellRinger) patrolBellRinger = Place("Звонарь дружины", work.frames[0], door, 0, false);
            if (patrolRingingPerson != councilCaller)
            {
                RestorePatrolRinger();
                patrolRingingPerson = councilCaller;
                if (patrolRingingPerson != null) patrolRingerWasVisible = patrolRingingPerson.figure.enabled;
            }
            if (patrolRingingPerson != null)
            {
                patrolRingingPerson.figure.enabled = patrolRingingPerson.breath.enabled = false;
                var hand = Owner(patrolRingingPerson).hand;
                if (hand) hand.enabled = false;
                var costume = library[Professions[CouncilTrade(patrolRingingPerson)]];
                work = costume.Find("Work") ?? work;
            }
            patrolBellRinger.enabled = true;
            SetDrawing(patrolBellRinger, work.At(age));
            PoseFigure(patrolBellRinger, door + FromScreen(Vector2.right * 12));
        }

        private void RestorePatrolRinger()
        {
            if (patrolRingingPerson != null && patrolRingingPerson.figure)
                patrolRingingPerson.figure.enabled = NetGuest ? netInSight.Contains(patrolRingingPerson) : patrolRingerWasVisible;
            patrolRingingPerson = null;
            if (patrolBellRinger) patrolBellRinger.enabled = false;
        }

        private void DrawPatrolBriefing(float w, float h)
        {
            if (councilPhase == CouncilPhase.PatrolRinging)
            {
                var plaque = new Rect(Mathf.Floor(w * .5f - 87), 10, 174, 29);
                HudPanel(plaque);
                DrawCouncilStamp(1 + Mathf.RoundToInt(Mathf.Sin(Time.time * 9)), plaque.x + 8, plaque.y + 5);
                HudText(plaque.x + 30, plaque.y + 5, "К лесному костру", HudGold);
                return;
            }
            float width = Mathf.Min(424, w - 22);
            var strip = new Rect(Mathf.Round((w - width) * .5f), h - 69, width, 57);
            HudPanel(strip);
            string rally = councilTime < PatrolBriefingSeconds * .5f
                ? "У брода видели чудовище. До рассвета дороги обходит дружина."
                : "Не попадайтесь в свет дозорных. Ищите укрытие и держите повязку под рукой.";
            var speaker = SeatFor(councilCaller);
            if (speaker != null && CouncilPortraitFigure(speaker.person))
            {
                CouncilHead(speaker, out var head, out _);
                DrawCouncilStamp(1, Mathf.Clamp(Mathf.Round(head.x - 10), 4, w - 24),
                    Mathf.Clamp(Mathf.Round(head.y - 17), 4, strip.y - 21));
            }
            HudCenter(strip.center.x, strip.y + 4, "Ночная дружина", HudGold);
            DrawWrapped(strip.x + 11, strip.y + 18, rally, strip.width - 22, HudPaper);
            float progress = Mathf.Clamp01(CouncilElapsed / PatrolBriefingSeconds);
            Bar(strip.x + 6, strip.yMax - 4, (strip.width - 12) * (1 - progress), 1, HudRim);
        }

        private void ApplyPatrolWound(Resident victim)
        {
            if (!WoundResident(victim)) return;
            Owner(victim).patrolBleeding = true;
            const string warning = "Дружина ранила вас · остановите кровь до рассвета";
            if (NetAuthority)
            {
                int peer = NetPeerOf(victim);
                if (peer > 0)
                {
                    netNotices[peer] = (warning, Time.timeSinceLevelLoad + 3.5f);
                    netUrgent.Add(peer);
                }
            }
            else if (victim == localResident) ItemNotice(warning);
        }

        private void ClearWound(Resident person)
        {
            var owner = Owner(person);
            owner.wounded = owner.patrolBleeding = false;
        }
    }
}
