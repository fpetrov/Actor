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
                    else if (card != null && (stage != card.stage || offer != card.offer)) reason = "order";
                }
                previous = current;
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
            Vector2 at = feet;
            var delta = vigilGoal - at;
            if (delta.sqrMagnitude <= vigilWithin * vigilWithin) return Vector2.zero;
            if (delta.sqrMagnitude < 90 * 90 && OpenSegment(at, vigilGoal)) return delta.normalized;
            if (now >= vigilRepath && vigilWaypoint >= vigilPath.Count)
            {
                PlanVillageRoute(at, vigilGoal, vigilPath);
                vigilWaypoint = 0;
                vigilRepath = now + .45;
            }
            while (vigilWaypoint < vigilPath.Count && (vigilPath[vigilWaypoint] - at).sqrMagnitude <= 3 * 3)
                ++vigilWaypoint;
            // Skip intermediate grid points only on a traversable segment.
            for (int i = Math.Min(vigilWaypoint + 5, vigilPath.Count - 1); i > vigilWaypoint; --i)
                if (OpenSegment(at, vigilPath[i])) { vigilWaypoint = i; break; }
            if (vigilWaypoint >= vigilPath.Count) return Vector2.zero;
            return (vigilPath[vigilWaypoint] - at).normalized;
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
