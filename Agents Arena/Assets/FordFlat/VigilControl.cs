using System;
using System.Collections.Generic;
using Actor.Protocol.Core.V1;
using Actor.Sdk;
using Actor.Transport.Grpc;
using UnityEngine;
using VA = Actor.Protocol.Vigil.V1;

namespace Actor.Presentation
{
    // The bridge lives on a joined guest. It has no reference to server seats,
    // room credentials or the station game's NetworkCharacter.
    public sealed partial class FordVillage
    {
        private bool vigilControl;
        private BridgeEndpoint vigilEndpoint;
        private ActorBridgeClient vigilBridge;
        private VigilAdapter vigilAdapter;
        private double vigilLastSnapshot, vigilRetryAt, vigilToolUntil;
        private int vigilRetries;

        private sealed class VigilAdapter : IActorGameAdapter, IActorExtension
        {
            private readonly FordVillage game;
            private ActorEventPublisher<VA.ChangeEvent> changed;
            private int lastHeard;
            private VA.Stamp previous;
            private bool wounded;
            private int stage, offer;

            public VigilAdapter(FordVillage game)
            {
                this.game = game;
                SelfActorId = "traveller-" + game.net.LocalPeer;
            }

            public GameIdentity Identity { get; } = new("vigil", FordRelease.VersionName);
            public string SelfActorId { get; }
            public ExtensionPackage Package { get; } = VA.VigilExtensionPackage.Create();

            public void Register(ActorCapabilityRegistry registry) => registry.RegisterExtension(this);
            public void Register(IActorExtensionRegistrar r)
            {
                r.RegisterObservation<VA.WatchObservation>("vigil.watch", "Owner and public watch state.",
                    _ => game.VigilFresh ? game.VigilWatch() : null);
                r.RegisterObservation<VA.NearbyObservation>("vigil.nearby", "Current visible surroundings.",
                    _ => game.VigilFresh ? game.VigilNearby() : null);
                r.RegisterObservation<VA.WorkObservation>("vigil.work", "Owner order and visible bench.",
                    _ => game.VigilFresh ? game.VigilWork() : null);
                r.RegisterObservation<VA.CouncilObservation>("vigil.council", "Public speech and private ballot.",
                    _ => game.VigilFresh ? game.VigilCouncil() : null);
                changed = r.RegisterEvent<VA.ChangeEvent>("vigil.change", "Owner state or phase changed.");
                r.RegisterCommand<VA.NavigateCommand>("vigil.navigate", "Renew or stop a movement intent.",
                    game.VigilNavigate, CommandDelivery.Latest);
                r.RegisterCommand<VA.ActionCommand>("vigil.act", "Submit an ordinary player action.", game.VigilAct);
                r.RegisterCommand<VA.VoiceCommand>("vigil.voice", "Speak while travelling or in discussion.", game.VigilVoice);
            }

            public void ObserveChanges()
            {
                if (!game.VigilFresh || previous?.Revision == game.netSnapshotSequence) return;
                var current = game.VigilStamp();
                var card = game.LocalVillageJob;
                bool hurt = game.IsWoundedResident(game.localResident);
                string reason = null;
                if (previous != null)
                {
                    if (previous.Round != current.Round || previous.Day != current.Day || previous.Phase != current.Phase)
                    {
                        game.ClearVigilInput();
                        reason = current.Phase == "ended" ? "ended" : "phase";
                    }
                    else if (hurt != wounded) reason = hurt ? "wounded" : "recovered";
                    else if (game.PersonalSerial > lastHeard) reason = "heard";
                    else if (card != null && (stage != card.stage || offer != card.offer)) reason = "order";
                }
                previous = current;
                lastHeard = game.PersonalSerial;
                wounded = hurt;
                stage = card?.stage ?? -1;
                offer = card?.offer ?? -1;
                if (reason != null)
                    changed.Publish(new VA.ChangeEvent {Stamp = current, Reason = reason}, SelfActorId, (ulong)current.Revision);
            }

            public void OnDisconnected()
            {
                previous = null;
                game.ClearVigilInput();
            }
        }

        private bool VigilFresh => NetGuest && net.IsClientReady && localResident != null &&
            netSeats.TryGetValue(net.LocalPeer, out var owner) && owner == localResident &&
            Time.realtimeSinceStartupAsDouble - vigilLastSnapshot < 1;

        private void ConfigureVigilControl()
        {
            if (netHeadlessWorld || !string.Equals(FordNetSession.Arg("--control-mode"), "actor",
                    StringComparison.OrdinalIgnoreCase)) return;
            vigilControl = true;
            if (Application.isBatchMode) Application.targetFrameRate = 60;
            try
            {
                vigilEndpoint = new BridgeEndpoint(FordNetSession.Arg("--actor-endpoint"),
                    Environment.GetEnvironmentVariable("ACTOR_BRIDGE_TOKEN"));
            }
            catch (Exception exception)
            {
                Debug.LogError("Vigil bridge configuration rejected (" + exception.GetType().Name + ").");
            }
        }

        private void PumpVigilControl()
        {
            if (vigilEndpoint == null) return;
            double now = Time.realtimeSinceStartupAsDouble;
            if (!VigilFresh)
            {
                ClearVigilInput();
                return;
            }
            if (vigilBridge == null)
            {
                vigilAdapter = new VigilAdapter(this);
                vigilBridge = new ActorBridgeClient(vigilAdapter, () => new GrpcActorTransport(),
                    new ActorBridgeOptions {ObservationRateHz = 10});
                _ = vigilBridge.StartAsync(vigilEndpoint);
            }
            if (netLastHeld != 0 && (now >= vigilToolUntil || !CraftOpen)) ReleaseVigilTool();
            if (vigilBridge.State == ActorConnectionState.Connected) vigilAdapter.ObserveChanges();
            vigilBridge.Pump(now);
            if (vigilBridge.State == ActorConnectionState.Connected)
            {
                vigilRetries = 0;
                vigilRetryAt = 0;
            }
            else if (vigilBridge.State == ActorConnectionState.Error)
            {
                ClearVigilInput();
                if (!vigilBridge.CanRetry || WatchFinished) return;
                if (vigilRetryAt <= 0) vigilRetryAt = now + Math.Min(5, 1 << Math.Min(3, vigilRetries++));
                if (now >= vigilRetryAt)
                {
                    vigilBridge.Abort();
                    vigilRetryAt = 0;
                    _ = vigilBridge.StartAsync(vigilEndpoint);
                }
            }
        }

        private void StopVigilControl()
        {
            vigilBridge?.Abort();
            vigilBridge?.Dispose();
            vigilBridge = null;
            vigilAdapter = null;
            if (vigilControl) ClearVigilInput();
            vigilRetryAt = 0;
            vigilRetries = 0;
        }

        private void ReleaseVigilTool()
        {
            if (NetGuest && CraftOpen && netLastHeld != 0) SendToolKeys(0, 0);
            netLastHeld = 0;
            vigilToolUntil = 0;
        }

        private void ClearVigilInput()
        {
            StopVigilRoute();
            ReleaseVigilTool();
        }

        private readonly List<Vector2> vigilPath = new();
        private int vigilWaypoint;
        private Vector2 vigilGoal;
        private float vigilWithin;
        private double vigilUntil, vigilRepath;
        private VA.Stamp vigilTravel;

        private void StopVigilRoute()
        {
            vigilPath.Clear();
            vigilWaypoint = 0;
            vigilTravel = null;
            vigilUntil = vigilRepath = 0;
        }

        private bool CanWalkVigil => !WatchFinished && !CouncilActive && !CraftOpen &&
            !ChangingShape && ResidentCanAct(localResident) && !OnlineMenuOpen;

        private bool VigilAccepts(VA.Stamp expected) => VigilFresh && expected != null &&
            expected.Round == netRound && expected.Day == watchDay && expected.Phase == VigilPhase &&
            expected.Revision > 0 && expected.Revision <= netSnapshotSequence &&
            netSnapshotSequence - expected.Revision <= 16;

        private static double VigilLease(CommandContext context) =>
            Time.realtimeSinceStartupAsDouble + Math.Clamp(
                (context.ExpiresAtUnixMs - DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()) / 1000d, 0, .8);

        private CommandOutcome VigilNavigate(CommandContext context, VA.NavigateCommand command)
        {
            if (command.Stop)
            {
                StopVigilRoute();
                return CommandOutcome.Accepted();
            }
            if (!VigilAccepts(command.Expected) || !CanWalkVigil)
                return CommandOutcome.Rejected("WatchChanged", "Movement requires a current active owner.");
            var p = command.Destination;
            if (p == null || !float.IsFinite(p.X) || !float.IsFinite(p.Y) || p.X < 0 || p.Y < 0 ||
                p.X >= map.width || p.Y >= map.height || !float.IsFinite(command.Within) ||
                command.Within < 2 || command.Within > 64)
                return CommandOutcome.Rejected("InvalidDestination", "Choose a point inside the valley.");
            var destination = new Vector2(p.X, p.Y);
            if (vigilTravel == null || (vigilGoal - destination).sqrMagnitude > 9) StopVigilRoute();
            vigilTravel = command.Expected;
            vigilGoal = destination;
            vigilWithin = command.Within;
            vigilUntil = VigilLease(context);
            return CommandOutcome.Accepted();
        }

        private Vector2 VigilDirection()
        {
            var now = Time.realtimeSinceStartupAsDouble;
            if (vigilTravel == null) return Vector2.zero;
            if (now >= vigilUntil || !CanWalkVigil || !VigilAccepts(vigilTravel))
            {
                StopVigilRoute();
                return Vector2.zero;
            }
            return VigilSteer(predictedGround, now, NetActorSpeed(localResident));
        }

        private Vector2 VigilSteer(Vector2 at, double now, float speed)
        {
            var delta = vigilGoal - at;
            if (delta.sqrMagnitude <= vigilWithin * vigilWithin || speed <= 0) return Vector2.zero;
            float step = speed * FordMotion.Step;
            bool reached = vigilWaypoint >= vigilPath.Count ||
                (vigilPath[vigilWaypoint] - at).sqrMagnitude < .25f;
            if (reached)
            {
                if (delta.sqrMagnitude <= 90 * 90 && VigilSegment(at, vigilGoal, speed))
                {
                    vigilWaypoint = vigilPath.Count;
                    return Vector2.ClampMagnitude(delta / step, 1);
                }
                ++vigilWaypoint;
                if (vigilWaypoint >= vigilPath.Count)
                {
                    if (now < vigilRepath) return Vector2.zero;
                    PlanVillageRoute(at, vigilGoal, vigilPath);
                    vigilRepath = now + .35;
                    vigilWaypoint = 0;
                }
                // Only test shortcuts at a turn. The collision check below uses
                // the actual motion tick, signed axes, X then Y and speed cap.
                int next = vigilWaypoint;
                for (int i = Math.Min(vigilWaypoint + 10, vigilPath.Count - 1); i > vigilWaypoint; --i)
                    if (VigilSegment(at, vigilPath[i], speed)) { vigilWaypoint = i; break; }
                // Consecutive trail nodes can both be open even when one
                // pixel of scenery prevents the real step between them.
                if (vigilWaypoint == next && next < vigilPath.Count && !VigilSegment(at, vigilPath[next], speed))
                    TryVigilDetour(at, vigilPath[next], speed);
            }
            if (vigilWaypoint >= vigilPath.Count) return Vector2.zero;
            return Vector2.ClampMagnitude((vigilPath[vigilWaypoint] - at) / step, 1);
        }

        private void TryVigilDetour(Vector2 at, Vector2 to, float speed)
        {
            var middle = (at + to) * .5f;
            var normal = Vector2.Perpendicular((to - at).normalized);
            for (int offset = 2; offset <= 12; offset += 2)
                for (int sign = 1; sign >= -1; sign -= 2)
                {
                    var via = middle + normal * (sign * offset);
                    // The second leg must start at the actual end of the
                    // first one after axis rounding, not an ideal waypoint.
                    if (!CanStand(via) || !TraceVigilSegment(at, via, speed, out var turn) ||
                        !VigilSegment(turn, to, speed)) continue;
                    vigilPath.Insert(vigilWaypoint, via);
                    return;
                }
        }

        private bool VigilSegment(Vector2 at, Vector2 to, float speed) =>
            TraceVigilSegment(at, to, speed, out _);

        private bool TraceVigilSegment(Vector2 at, Vector2 to, float speed, out Vector2 reached)
        {
            reached = at;
            float step = speed * FordMotion.Step;
            int limit = Mathf.Min(160, Mathf.CeilToInt(Vector2.Distance(at, to) / step) + 1);
            for (int i = 0; i < limit; ++i)
            {
                var aim = FordMotion.Axis.Of((to - at) / step);
                var next = AdvanceMap(at, aim, speed);
                if ((next - to).sqrMagnitude < .25f) { reached = next; return true; }
                if ((at - next).sqrMagnitude < .01f) return false;
                at = next;
            }
            return false;
        }

        private int VigilRouteRemaining()
        {
            if (vigilTravel == null) return 0;
            Vector2 previous = feet;
            float distance = 0;
            for (int i = vigilWaypoint; i < vigilPath.Count; ++i)
            {
                distance += Vector2.Distance(previous, vigilPath[i]);
                previous = vigilPath[i];
            }
            return Mathf.CeilToInt(distance + Vector2.Distance(previous, vigilGoal));
        }
    }
}
