using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum PatrolPhase : byte { Walk, Aim, Chase, Fire, Reload }

        private const float PatrolSightRange = 100, PatrolSightCos = .6691306f;
        private const float PatrolWalkSpeed = 34, PatrolChaseSpeed = 48;
        private const float PatrolReleaseGrace = 8, PatrolSafeRadius = 150;
        private const float PatrolWindup = 1.2f, PatrolShotDuration = .23f;
        private const float PatrolChaseSeconds = 2.8f, PatrolReloadSeconds = 3.8f;
        private const float PatrolPairGap = 24, PatrolSpawnGap = 105;

        private sealed class PatrolRoute
        {
            readonly Rect area;
            public readonly Vector2[] points;

            public PatrolRoute(float left, float top, float right, float bottom, params Vector2[] points)
            {
                area = Rect.MinMaxRect(left, top, right, bottom);
                this.points = points;
            }

            public bool Contains(Vector2 at) => area.Contains(at);
        }

        private sealed class PatrolGuard
        {
            public byte id;
            public Vector2 position, look, shotPoint;
            public PatrolPhase phase;
            public float phaseAt;
            public bool moving;
            public PatrolGuard partner;
            public int nextCorner, routeDirection;
            public float nextSearch, chaseUntil, restartAt, blockedSince;
            public bool triedChase;
            public Resident target;
            public Vector2 lastSeen;
            public readonly List<Vector2> backtrack = new(24);

            public bool onSnapshot;
            public Vector2 from, to, toLook;
            public float snapshotAt, snapshotDuration;
        }

        // Each pair has its own circuit, surveyed on the village passage mask with
        // the broken bridge, witch's stall and every possible rune site blocked out.
        private static readonly PatrolRoute[] PatrolRoutes = {
            // Herb gardens and the witch's track.
            new(258, 300, 620, 610,
                new(384,408), new(404,400), new(480,356), new(564,388), new(556,416),
                new(560,484), new(592,500), new(604,544), new(584,560), new(488,584),
                new(452,556), new(368,552), new(300,468), new(364,428)),
            // Northern sanctuary and pine trail.
            new(743, 132, 1162, 517,
                new(804,284), new(852,328), new(956,368), new(980,368), new(1000,476),
                new(1096,408), new(1136,316), new(1092,228), new(1080,216), new(1068,224),
                new(956,196), new(932,184), new(924,180), new(904,180), new(872,200),
                new(860,204), new(856,204), new(824,220)),
            // Bell square, bakehouse and southern yards.
            new(660, 614, 1198, 900,
                new(852,700), new(928,688), new(932,716), new(936,716), new(948,732),
                new(984,748), new(960,776), new(952,776), new(944,784), new(944,792),
                new(944,856), new(912,836), new(904,836), new(848,816), new(848,820),
                new(852,792), new(848,760), new(836,748), new(852,708)),
            // Granary road and the scrub above it.
            new(1470, 325, 1840, 718,
                new(1492,356), new(1596,368), new(1668,428), new(1688,452), new(1700,456),
                new(1768,488), new(1772,504), new(1788,524), new(1788,540), new(1772,560),
                new(1772,564), new(1768,564), new(1764,580), new(1764,620), new(1780,636),
                new(1764,676), new(1600,692), new(1640,664), new(1640,656), new(1636,648),
                new(1600,608), new(1496,528), new(1496,360)),
            // Ferry woods and the outer ford.
            new(1360, 795, 1750, 1245,
                new(1528,1016), new(1540,1032), new(1612,1032), new(1632,1024), new(1640,1004),
                new(1644,1072), new(1640,1076), new(1696,1136), new(1700,1200), new(1676,1232),
                new(1668,1236), new(1596,1236), new(1564,1204), new(1556,1204), new(1552,1208),
                new(1464,1180), new(1440,1184), new(1380,1128), new(1392,1092), new(1420,1092), new(1524,1016)),
            // Western wood and meadow.
            new(220, 805, 650, 1215,
                new(300,832), new(400,852), new(492,920), new(528,972), new(444,1020),
                new(368,1008), new(344,1008), new(308,1012), new(268,1056), new(244,1000), new(248,932)),
        };

        private readonly List<PatrolGuard> patrols = new(12);
        private float patrolAlertAt;

        private static bool PatrolOutsideCouncil(Vector2 at) =>
            (at - councilFireAt).sqrMagnitude >= PatrolSafeRadius * PatrolSafeRadius;

        private static bool PatrolCanEnter(PatrolRoute route, Vector2 at) =>
            route.Contains(at) && PatrolOutsideCouncil(at);

        private bool IsPatrolTraveller(Resident person) => person != null && (person == watchHunter ||
            (NetAuthority ? NetIsHuman(person) : person == localResident || person == secondTraveller));

        private bool PatrolTargetable(Resident person) => IsPatrolTraveller(person) &&
            !ResidentFallen(person) && !IsWoundedResident(person) && !IsBatFlying(person);

        private bool PatrolSpawnClear(Vector2 at)
        {
            if (!PatrolOutsideCouncil(at) || !CanStand(at)) return false;
            foreach (var person in residents)
                if (IsPatrolTraveller(person) && !ResidentFallen(person) &&
                    (at - person.at).sqrMagnitude < PatrolSpawnGap * PatrolSpawnGap)
                    return false;
            return true;
        }

        private static int PatrolCorner(PatrolRoute route, int corner, int direction) =>
            (corner + direction + route.points.Length) % route.points.Length;

        private void StartPatrols(int seed, float now)
        {
            EndPatrols();
            if (NetGuest) return;
            patrolAlertAt = now + PatrolReleaseGrace;
            var random = new System.Random(seed);
            for (int district = 0; district < PatrolRoutes.Length; district++)
            {
                var route = PatrolRoutes[district];
                int first = random.Next(route.points.Length), direction = random.Next(2) == 0 ? 1 : -1;
                for (int attempt = 0; attempt < route.points.Length; attempt++)
                {
                    int rearCorner = (first + attempt) % route.points.Length;
                    int next = PatrolCorner(route, rearCorner, direction);
                    Vector2 rear = route.points[rearCorner], delta = route.points[next] - rear;
                    if (delta.sqrMagnitude < 35 * 35) continue;
                    Vector2 look = delta.normalized, lead = rear + look * PatrolPairGap;
                    if (!PatrolSpawnClear(rear) || !PatrolSpawnClear(lead) || !OpenSegment(rear, lead)) continue;
                    var scout = MakePatrolGuard(district * 2, lead, look, next, direction, now);
                    var follower = MakePatrolGuard(district * 2 + 1, rear, look, next, direction, now);
                    scout.partner = follower;
                    follower.partner = scout;
                    patrols.Add(scout);
                    patrols.Add(follower);
                    break;
                }
            }
        }

        private static PatrolGuard MakePatrolGuard(int id, Vector2 at, Vector2 look, int next, int direction, float now) =>
            new() { id = (byte)id, position = at, look = look, nextCorner = next, routeDirection = direction,
                    nextSearch = now + id * .021f, phaseAt = now, blockedSince = -1 };

        private void EndPatrols()
        {
            patrols.Clear();
            patrolAlertAt = 0;
        }

        private void StepPatrols(float now, float dt)
        {
            if (patrols.Count == 0 || NetGuest) return;
            if (!MoonIsUp || WatchFinished) { EndPatrols(); return; }
            dt = Mathf.Clamp(dt, 0, .1f);
            foreach (var guard in patrols)
            {
                guard.moving = false;
                var route = PatrolRoutes[guard.id / 2];
                switch (guard.phase)
                {
                    case PatrolPhase.Walk: StepPatrolWalk(guard, route, now, dt); break;
                    case PatrolPhase.Aim: StepPatrolAim(guard, route, now, dt); break;
                    case PatrolPhase.Chase: StepPatrolChase(guard, route, now, dt); break;
                    case PatrolPhase.Fire: StepPatrolShot(guard, route, now); break;
                    case PatrolPhase.Reload:
                        if (now - guard.phaseAt >= PatrolReloadSeconds) SetPatrolPhase(guard, PatrolPhase.Walk, now);
                        StepPatrolRoute(guard, route, now, dt);
                        break;
                }
            }
        }

        private static void SetPatrolPhase(PatrolGuard guard, PatrolPhase phase, float now)
        {
            guard.phase = phase;
            guard.phaseAt = now;
        }

        private bool PatrolSightLeg(PatrolRoute route, Vector2 start, Vector2 destination)
        {
            if (!PatrolCanEnter(route, destination)) return false;
            int steps = Mathf.Max(1, Mathf.CeilToInt((destination - start).magnitude / 4));
            for (int i = 1; i <= steps; i++)
            {
                var at = Vector2.Lerp(start, destination, (float)i / steps);
                if (!PatrolOutsideCouncil(at) || !CanStand(at)) return false;
            }
            return true;
        }

        private Vector2 PatrolSightTip(PatrolGuard guard, Vector2 direction)
        {
            var route = PatrolRoutes[guard.id / 2];
            Vector2 reached = guard.position, step = direction.normalized * 4;
            for (int i = 0; i < PatrolSightRange / 4; i++)
            {
                Vector2 at = reached + step;
                if (!PatrolCanEnter(route, at) || !CanStand(at)) break;
                reached = at;
            }
            return reached;
        }

        private bool PatrolSees(PatrolGuard guard, PatrolRoute route, Resident person, bool cone, float range)
        {
            if (!PatrolTargetable(person)) return false;
            Vector2 offset = person.at - guard.position;
            float distanceSquared = offset.sqrMagnitude;
            if (distanceSquared > range * range || !PatrolCanEnter(route, person.at)) return false;
            if (cone && distanceSquared > 1 && Vector2.Dot(guard.look, offset) < PatrolSightCos * Mathf.Sqrt(distanceSquared))
                return false;
            return PatrolSightLeg(route, guard.position, person.at);
        }

        private bool PatrolClaimed(PatrolGuard guard, Resident person)
        {
            foreach (var other in patrols)
                if (other != guard && other.target == person &&
                    other.phase is PatrolPhase.Aim or PatrolPhase.Chase or PatrolPhase.Fire)
                    return true;
            return false;
        }

        private void StepPatrolWalk(PatrolGuard guard, PatrolRoute route, float now, float dt)
        {
            StepPatrolRoute(guard, route, now, dt);
            if (now < patrolAlertAt || now < guard.nextSearch || now < guard.restartAt ||
                guard.backtrack.Count > 0 || CouncilClearingOccupied) return;
            guard.nextSearch = now + .17f;
            Resident nearest = null;
            float best = PatrolSightRange * PatrolSightRange;
            foreach (var person in residents)
            {
                float distance = (person.at - guard.position).sqrMagnitude;
                if (distance >= best || !PatrolSees(guard, route, person, true, PatrolSightRange) ||
                    PatrolClaimed(guard, person)) continue;
                nearest = person;
                best = distance;
            }
            if (nearest == null) return;
            guard.target = nearest;
            guard.lastSeen = nearest.at;
            guard.triedChase = false;
            guard.backtrack.Add(guard.position);
            SetPatrolPhase(guard, PatrolPhase.Aim, now);
        }

        private void StepPatrolAim(PatrolGuard guard, PatrolRoute route, float now, float dt)
        {
            if (CouncilClearingOccupied || !PatrolTargetable(guard.target) || !PatrolCanEnter(route, guard.target.at))
            {
                StopPatrolPursuit(guard, now);
                return;
            }
            bool winding = now - guard.phaseAt < PatrolWindup;
            if (now >= guard.nextSearch || !winding)
            {
                guard.nextSearch = now + .075f;
                if (!PatrolSees(guard, route, guard.target, true, PatrolSightRange))
                {
                    if (guard.triedChase) StopPatrolPursuit(guard, now);
                    else
                    {
                        guard.triedChase = true;
                        guard.chaseUntil = now + PatrolChaseSeconds;
                        SetPatrolPhase(guard, PatrolPhase.Chase, now);
                    }
                    return;
                }
                guard.lastSeen = guard.target.at;
            }
            TurnPatrol(guard, guard.lastSeen - guard.position, dt);
            if (winding) return;
            guard.look = (guard.lastSeen - guard.position).normalized;
            if (guard.look.sqrMagnitude < .001f) guard.look = Vector2.down;
            guard.shotPoint = guard.lastSeen;
            SetPatrolPhase(guard, PatrolPhase.Fire, now);
            PlayCombat(CombatCue.PatrolShot, guard.position);
        }

        private void StepPatrolChase(PatrolGuard guard, PatrolRoute route, float now, float dt)
        {
            if (now >= guard.chaseUntil || CouncilClearingOccupied || !PatrolTargetable(guard.target) ||
                !PatrolCanEnter(route, guard.target.at))
            {
                StopPatrolPursuit(guard, now);
                return;
            }
            if (now >= guard.nextSearch)
            {
                guard.nextSearch = now + .16f;
                if (PatrolSees(guard, route, guard.target, false, PatrolSightRange + 14))
                {
                    guard.lastSeen = guard.target.at;
                    if (now - guard.phaseAt >= .32f && PatrolSees(guard, route, guard.target, true, PatrolSightRange - 10))
                    {
                        SetPatrolPhase(guard, PatrolPhase.Aim, now);
                        return;
                    }
                }
            }
            if ((guard.lastSeen - guard.position).sqrMagnitude <= 4 ||
                !MovePatrol(guard, route, guard.lastSeen, PatrolChaseSpeed, dt))
            {
                if (dt > 0) StopPatrolPursuit(guard, now);
                return;
            }
            if ((guard.position - guard.backtrack[^1]).sqrMagnitude > 49)
                guard.backtrack.Add(guard.position);
        }

        private void StepPatrolShot(PatrolGuard guard, PatrolRoute route, float now)
        {
            if (now - guard.phaseAt < PatrolShotDuration) return;
            if (!CouncilClearingOccupied && PatrolTargetable(guard.target) &&
                (guard.target.at - guard.shotPoint).sqrMagnitude <= 13 * 13 &&
                PatrolSees(guard, route, guard.target, false, PatrolSightRange))
                ApplyPatrolWound(guard.target);
            guard.target = null;
            SetPatrolPhase(guard, PatrolPhase.Reload, now);
        }

        private static void StopPatrolPursuit(PatrolGuard guard, float now)
        {
            guard.target = null;
            guard.restartAt = now + 2.2f;
            SetPatrolPhase(guard, PatrolPhase.Walk, now);
        }

        private void StepPatrolRoute(PatrolGuard guard, PatrolRoute route, float now, float dt)
        {
            while (guard.backtrack.Count > 0)
            {
                int last = guard.backtrack.Count - 1;
                if ((guard.backtrack[last] - guard.position).sqrMagnitude > .16f)
                {
                    if (MovePatrol(guard, route, guard.backtrack[last], PatrolWalkSpeed, dt) || dt <= 0) return;
                    if (guard.blockedSince < 0) guard.blockedSince = now;
                    if (now - guard.blockedSince < .8f) return;
                }
                guard.backtrack.RemoveAt(last);
                guard.blockedSince = -1;
            }
            Vector2 to = route.points[guard.nextCorner];
            if ((to - guard.position).sqrMagnitude <= .16f)
            {
                guard.nextCorner = PatrolCorner(route, guard.nextCorner, guard.routeDirection);
                to = route.points[guard.nextCorner];
            }

            var partner = guard.partner;
            Vector2 direction = (to - guard.position).normalized;
            float speed = PatrolWalkSpeed;
            if (partner != null && (guard.id & 1) != 0 && partner.nextCorner == guard.nextCorner)
            {
                Vector2 separation = partner.position - guard.position;
                float ahead = Vector2.Dot(separation, direction);
                if (ahead > 0 && separation.sqrMagnitude < (PatrolPairGap + 9) * (PatrolPairGap + 9))
                    speed = Mathf.Min(speed, Mathf.Max(0, ahead - PatrolPairGap + 4) * 10);
                else if (ahead > PatrolPairGap + 9 && partner.phase is PatrolPhase.Walk or PatrolPhase.Reload)
                    speed += 6;
            }

            if (speed <= 0 || dt <= 0) return;
            if (MovePatrol(guard, route, to, speed, dt))
            {
                guard.blockedSince = -1;
                return;
            }
            if (guard.blockedSince < 0) guard.blockedSince = now;
            if (now - guard.blockedSince < 1) return;

            // In case a dynamic obstacle shifts, reverse toward the last clear corner.
            guard.nextCorner = PatrolCorner(route, guard.nextCorner, -guard.routeDirection);
            guard.routeDirection = -guard.routeDirection;
            guard.blockedSince = -1;
        }

        private static void TurnPatrol(PatrolGuard guard, Vector2 direction, float dt)
        {
            if (direction.sqrMagnitude < .001f) return;
            float from = Mathf.Atan2(guard.look.y, guard.look.x) * Mathf.Rad2Deg;
            float to = Mathf.Atan2(direction.y, direction.x) * Mathf.Rad2Deg;
            float angle = Mathf.MoveTowardsAngle(from, to, dt * 540) * Mathf.Deg2Rad;
            guard.look = new Vector2(Mathf.Cos(angle), Mathf.Sin(angle));
        }

        private bool MovePatrol(PatrolGuard guard, PatrolRoute route, Vector2 to, float speed, float dt)
        {
            Vector2 step = Vector2.ClampMagnitude(to - guard.position, speed * dt);
            if (step.sqrMagnitude <= .0001f) return false;
            Vector2 next = guard.position + step;
            if (!PatrolCanEnter(route, next) || !OpenSegment(guard.position, next)) return false;
            guard.position = next;
            guard.moving = true;
            TurnPatrol(guard, step, dt);
            return true;
        }

        private static void WritePatrolPoint(BinaryWriter writer, Vector2 at)
        {
            // Quantization at half a map pixel is finer than a world sprite pixel.
            writer.Write((ushort)Mathf.RoundToInt(at.x * 2));
            writer.Write((ushort)Mathf.RoundToInt(at.y * 2));
        }

        private static Vector2 ReadPatrolPoint(BinaryReader reader) =>
            new(reader.ReadUInt16() * .5f, reader.ReadUInt16() * .5f);

        private void NetWritePatrols(BinaryWriter writer, float now, Vector2? viewpoint)
        {
            int count = 0;
            foreach (var guard in patrols) if (NetInRange(viewpoint, guard.position)) count++;
            writer.Write((byte)count);
            foreach (var guard in patrols)
            {
                if (!NetInRange(viewpoint, guard.position)) continue;
                writer.Write(guard.id);
                writer.Write((byte)((byte)guard.phase | (guard.moving ? 128 : 0)));
                writer.Write((byte)Mathf.Clamp(Mathf.RoundToInt((now - guard.phaseAt) * 60), 0, 255));
                WritePatrolPoint(writer, guard.position);
                float angle = Mathf.Atan2(guard.look.y, guard.look.x);
                writer.Write((byte)(Mathf.RoundToInt(angle * (128 / Mathf.PI)) & 255));
                if (guard.phase == PatrolPhase.Fire) WritePatrolPoint(writer, guard.shotPoint);
            }
        }

        private void NetReadPatrols(BinaryReader reader, float now)
        {
            int count = reader.ReadByte(), seen = 0;
            if (count > PatrolRoutes.Length * 2) throw new InvalidDataException("Invalid patrol count.");
            for (int i = 0; i < count; i++)
            {
                byte id = reader.ReadByte(), state = reader.ReadByte(), age = reader.ReadByte();
                var phase = (PatrolPhase)(state & 127);
                if (id >= PatrolRoutes.Length * 2 || (seen & (1 << id)) != 0 || phase > PatrolPhase.Reload)
                    throw new InvalidDataException("Invalid patrol pose.");
                seen |= 1 << id;
                Vector2 to = ReadPatrolPoint(reader);
                float angle = reader.ReadByte() * (Mathf.PI / 128);
                var look = new Vector2(Mathf.Cos(angle), Mathf.Sin(angle));
                var shotPoint = phase == PatrolPhase.Fire ? ReadPatrolPoint(reader) : to;
                PatrolGuard guard = null;
                foreach (var other in patrols) if (other.id == id) { guard = other; break; }
                if (guard == null)
                {
                    guard = new PatrolGuard { id = id, position = to, look = look };
                    patrols.Add(guard);
                }
                guard.snapshotDuration = guard.onSnapshot ? Mathf.Clamp(now - guard.snapshotAt, .08f, .22f) : .125f;
                guard.snapshotAt = now;
                guard.onSnapshot = true;
                guard.from = guard.position;
                guard.to = to;
                guard.toLook = look;
                if (netReceived && phase == PatrolPhase.Fire && guard.phase != PatrolPhase.Fire && age <= 12)
                    PlayCombat(CombatCue.PatrolShot, to);
                guard.phaseAt = now - age / 60f;
                guard.phase = phase;
                guard.moving = (state & 128) != 0;
                guard.shotPoint = shotPoint;
            }
            for (int i = patrols.Count - 1; i >= 0; i--)
                if ((seen & (1 << patrols[i].id)) == 0) patrols.RemoveAt(i);
        }

        private void StepPatrolPresentation(float now, float dt)
        {
            foreach (var guard in patrols)
            {
                guard.position = Vector2.Lerp(guard.from, guard.to, (now - guard.snapshotAt) / guard.snapshotDuration);
                TurnPatrol(guard, guard.toLook, dt);
            }
        }
    }
}
