#if UNITY_EDITOR
using System;
using System.Collections;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using UnityEngine.SceneManagement;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Exercise real scenes, commands, recipient-specific packets and their regular decoder.
        // This fixture supplies only the connected peer identities. The native room suite covers sockets and DTLS.
        public static IEnumerator VerifyOnlineProjection(Action<string> report)
        {
            string path = SceneManager.GetActiveScene().path;
            for (int suite = 0; suite < 6; suite++)
            {
                var serverScene =
                    EditorSceneManager.LoadSceneInPlayMode(path, new LoadSceneParameters(LoadSceneMode.Single));
                for (int frame = 0; frame < 180 && !serverScene.isLoaded; frame++)
                    yield return null;
                var server = VillageIn(serverScene);
                var clientScene =
                    EditorSceneManager.LoadSceneInPlayMode(path, new LoadSceneParameters(LoadSceneMode.Additive));
                for (int frame = 0; frame < 180 && !clientScene.isLoaded; frame++)
                    yield return null;
                var client = VillageIn(clientScene);
                for (int i = 0; i < 180 && (!server.satchelReady || !client.satchelReady || !FordNetSession.Active);
                     i++)
                    yield return null;
                if (!server.satchelReady || !client.satchelReady || !FordNetSession.Active)
                    throw new InvalidOperationException("The two Ford scenes failed to initialize");
                using var room = new RoomProjectionCheck(server, client, report);
                if (suite == 0)
                {
                    server.VerifyVigilHearing(room);
                    server.VerifyWorkshopAndVisibility(room, client);
                }
                else if (suite == 1)
                    server.VerifyWorldResume(room, client);
                else if (suite == 2)
                    server.VerifyExpiredHunter(room, client);
                else if (suite == 3)
                {
                    server.VerifyMonsterTravelProjection(room, client);
                    server.VerifyCouncilEndings(room, client);
                }
                else if (suite == 4)
                    server.VerifySpeechProjection(room, client);
                else
                    server.VerifyGuestLetters(room, client);
            }
            static FordVillage VillageIn(Scene scene)
            {
                foreach (var root in scene.GetRootGameObjects())
                {
                    var village = root.GetComponentInChildren<FordVillage>();
                    if (village)
                        return village;
                }
                throw new InvalidOperationException("Missing village in " + scene.path);
            }
        }

        private void VerifyMonsterTravelProjection(RoomProjectionCheck room,FordVillage client)
        {
            var hunter=netSeats[1];
            var witness=netSeats[2];
            timeOfDay=.91f;
            vigil=Vigil.OnWatch;
            vampireNight=true;
            rivalTraveller=hunter;
            hunter.at=roosts[0];
            witness.at=roosts[1];
            var role=netPoses[hunter];
            role.marked=role.wolf=true;
            role.morph=1;
            netPoses[hunter]=role;
            bool started=false;
            WithNetPeer(1,()=>started=StartBatFlight(1));
            room.Check(started && Owner(hunter).flightTarget==roosts[1],"The authority chooses a valid bat destination");
            room.Project(1);
            room.Check(client.VampireForm && client.IsBatFlying(client.localResident) &&
                client.Owner(client.localResident).flightReady>Time.timeSinceLevelLoad,
                "The flying player receives the vampire form and private cooldown before landing");
            AdvanceBatFlights(Time.timeSinceLevelLoad+BatFlightSeconds);
            room.Project(1);
            room.Check(client.feet==roosts[1] && client.cameraFocus==roosts[1] && client.Owner(client.localResident).flightArrived,
                "The authoritative landing snaps the real client position and camera");
            room.Project(2);
            var replica=client.NetResident(NetResidentId(hunter));
            room.Check(client.Owner(replica).flightArrived && !client.carriesWolfMark && client.Owner(replica).flightReady==0,
                "A nearby witness receives the arriving swarm without the private mark or cooldown");

            ++netRound;
            vampireNight=false;
            Owner(hunter).flightUntil=0;
            WritePrint(witness,witness.at,Vector2.right,FordItem.None,Time.timeSinceLevelLoad);
            room.Project(2);
            room.Check(!client.hearthPrints.Exists(print=>print.kind==FordItem.None),"The civilian snapshot cannot reveal werewolf scent");
            room.Project(1);
            room.Check(client.hearthPrints.Exists(print=>print.kind==FordItem.None),"The transformed werewolf receives recent scent prints");
        }

        private void VerifyCouncilEndings(RoomProjectionCheck room, FordVillage client)
        {
            foreach (bool vampire in new[] { false, true })
            foreach (bool expelMarked in new[] { false, true })
            {
                vigil = Vigil.VillageWins;
                NetStartWatch();
                vampireNight = vampire;
                var guest = rivalTraveller == netSeats[1] ? 2 : 1;
                var civilian = netSeats[guest];
                var third = residents.Find(person => person != rivalTraveller && person != civilian);
                foreach (var person in residents)
                    Owner(person).lost = person != civilian && person != rivalTraveller && person != third;
                civilian.at = CouncilBellDoor;
                timeOfDay = .66f;
                WithNetPeer(guest, () => room.Check(TryRingCouncil() && CouncilSeats.Count == 3,
                    "A three-seat council convenes before either form is revealed"));
                StepCouncil(RingSeconds + .1f);
                StepCouncil(TalkSeconds + .1f);
                var target = SeatFor(expelMarked ? rivalTraveller : third);
                foreach (var seat in CouncilSeats)
                    seat.ballot = seat == target ? Abstain : target.number - 1;
                StepCouncil(VoteSeconds + .1f);
                StepCouncil(VerdictSeconds + .1f);
                room.Project(guest);
                room.AsControlledGuest(() =>
                {
                    var result = client.VigilWatch();
                    room.Check(result.Result == (expelMarked ? "village" : "") &&
                        result.ResultText == (expelMarked ? "На сходе изгнали монстра" : "") &&
                        !client.vampireNight && result.Role == "villager",
                        "Council leaves the last civilian in play, or reports a monster exile without naming its form, vampire=" + vampire);
                });
                if (expelMarked) continue;

                room.Check(WoundResident(civilian), "The last civilian can be wounded");
                CheckWatchAfterLoss();
                room.Check(WatchRunning, "A wound does not eliminate the last civilian before the healing deadline");
                ClearWound(civilian);
                ResolveWatchDawn();
                room.Check(WatchRunning && !ResidentFallen(civilian), "A healed last civilian survives dawn and keeps playing");

                room.Check(WoundResident(civilian), "The last civilian can be wounded again after treatment");
                ResolveWatchDawn();
                room.Project(guest);
                room.AsControlledGuest(() =>
                {
                    var result = client.VigilWatch();
                    room.Check(result.Result == "monster" && result.Out && client.WatchCaption == "Деревня пала" &&
                        result.ResultText == "В деревне не осталось мирных жителей" && !client.vampireNight,
                        "The last untreated civilian dies at dawn and the guest sees the monster win without learning its form");
                });
            }
        }

        private sealed class RoomProjectionCheck : IDisposable
        {
            public readonly FordNetSession session;
            private readonly FordVillage server, client;
            private readonly Action<string> record;
            private readonly int[] peers = { 1, 2 };
            private int commandSequence;
            public int Snapshots { get; private set; }

            public RoomProjectionCheck(FordVillage server, FordVillage client, Action<string> record)
            {
                this.server = server;
                this.client = client;
                this.record = record;
                session = FordNetSession.Active;
                if (session.IsOnline || session.Busy)
                    throw new InvalidOperationException("Expected an idle test room");
                SetSession(nameof(FordNetSession.IsAuthority), true);
                SetSession(nameof(FordNetSession.Peers), peers);
                SetSession(nameof(FordNetSession.OwnerPeer), 1);
                server.OnlineFrame(Time.timeSinceLevelLoad, .01f);
                client.net = session;
            }
            public void Check(bool condition, string label)
            {
                if (!condition)
                    throw new InvalidDataException(label);
                record(label);
            }
            private void SetSession(string name, object value) =>
                typeof(FordNetSession).GetProperty(name).SetValue(session, value);
            public void DropWorker(int peer=1)
            {
                SetSession(nameof(FordNetSession.Peers), Array.FindAll(session.Peers, p => p != peer));
                var signal =
                    typeof(FordNetSession)
                        .GetField(nameof(FordNetSession.PeerLeft), BindingFlags.Instance | BindingFlags.NonPublic);
                ((Action<int>)signal.GetValue(session)).Invoke(peer);
            }
            public void ResumeWorker()
            {
                var connected = new System.Collections.Generic.List<int>(session.Peers) { 1 };
                connected.Sort();
                SetSession(nameof(FordNetSession.Peers), connected.ToArray());
                server.NetJoin(1, "Марта");
            }
            public void Admit(int peer)
            {
                var connected = new System.Collections.Generic.List<int>(session.Peers) { peer };
                SetSession(nameof(FordNetSession.Peers), connected.ToArray());
                server.NetJoin(peer, "Путник");
            }
            public void CheckCompanionRoomTab()
            {
                var tab = client.LobbyTab();
                Check(!tab.Overlaps(new Rect(57, 13, 28, 27)),
                      "The offline companion portrait and the F4 room tab have distinct hit boxes");
                AsClient(() =>
                {
                    // Suppress the directory refresh. The menu still consumes its ordinary mouse input.
                    SetSession(nameof(FordNetSession.Busy), true);
                    var mouse = Mouse.current;
                    var scale = HudScale;
                    var point = new Vector2(tab.center.x * scale, Screen.height - tab.center.y * scale);
                    try
                    {
                        InputSystem.QueueStateEvent(mouse, new MouseState { position = point, buttons = 1 });
                        InputSystem.Update();
                        bool handled = client.HandleOnlineMenu(session, Screen.width / scale, Screen.height / scale,
                                                              Keyboard.current, mouse);
                        Check(handled && client.OnlineMenuOpen, "Clicking the moved room tab opens the lobby");
                    }
                    finally
                    {
                        InputSystem.QueueStateEvent(mouse, new MouseState { position = point });
                        InputSystem.Update();
                        client.CloseOnlineMenu();
                        SetSession(nameof(FordNetSession.Busy), false);
                    }
                });
            }
            public void Craft(int peer, WorkMessage kind, CraftHeld held = 0)
            {
                using var stream = new MemoryStream();
                using var writer = new BinaryWriter(stream);
                writer.Write(CraftCommand);
                writer.Write(server.netRound);
                writer.Write(++commandSequence);
                writer.Write((byte)kind);
                if (kind == WorkMessage.Controls)
                {
                    writer.Write((byte)0);
                    writer.Write((byte)held);
                }
                var bytes = stream.ToArray();
                server.NetReceiveCommand(peer, bytes, bytes.Length);
            }
            public void AsClient(Action inspect)
            {
                SetSession(nameof(FordNetSession.IsAuthority), false);
                try
                {
                    inspect();
                }
                finally
                {
                    SetSession(nameof(FordNetSession.IsAuthority), true);
                }
            }
            // Only set the owned-input flag while evaluating the adapter.
            // The projection fixture has no transport for RTT interpolation.
            public void AsControlledGuest(Action inspect)
            {
                SetSession(nameof(FordNetSession.IsClientReady), true);
                try { AsClient(inspect); }
                finally { SetSession(nameof(FordNetSession.IsClientReady), false); }
            }
            public void Project(int peer)
            {
                ++server.netSerial;
                server.NetSendState(peer);
                var bytes = server.netBuffer.ToArray();
                SetSession(nameof(FordNetSession.LocalPeer), peer);
                AsClient(() => client.NetReceiveState(bytes, bytes.Length));
                Snapshots++;
            }
            public void Dispose()
            {
                server.NetForget();
                client.NetForget();
                client.netReceived = false;
                session.SetRoundStarted(false);
                SetSession(nameof(FordNetSession.IsAuthority), false);
                SetSession(nameof(FordNetSession.Peers), Array.Empty<int>());
                SetSession(nameof(FordNetSession.LocalPeer), 0);
                SetSession(nameof(FordNetSession.OwnerPeer), 0);
            }
        }
        private void StageOfflineCouncil()
        {
            BeginWatch(false);
            feet = CouncilBellDoor;
            timeOfDay = .66f;
            if (!TryRingCouncil())
                throw new InvalidDataException("Failed to stage offline council");
            for (int i = 0; i < 50 && !CouncilClearingOccupied; i++)
                StepCouncil(.1f);
        }

        private bool EmptyStart()
        {
            if (looseItems.Count!=0) return false;
            foreach (var person in residents)
            {
                var owner=Owner(person);
                if (owner.bag.Active!=-1 || owner.coins!=StartingCoins) return false;
                for (int i=0;i<FordSatchel.Size;i++)
                    if (owner.bag.Count(i)!=0 || owner.bag.Item(i)!=FordItem.None) return false;
            }
            return true;
        }

        private void VerifyWorkshopAndVisibility(RoomProjectionCheck room, FordVillage client)
        {
            float now = Time.timeSinceLevelLoad;
            room.Check(EmptyStart(),"New network seats start empty and retain the starting purse");
            Owner(netSeats[1]).bag.Add(FordItem.Oil,1);
            SpawnItem(FordItem.Bread,1,flatView.StartAt);
            NetStartWatch();
            room.Check(EmptyStart(),"Starting a watch clears pre-game supplies and ground drops");
            int humans = netSeats.Count, bots = residents.Count - humans;
            room.Check(WatchRunning && humans == 2 && bots > 0 && netSeats.ContainsValue(rivalTraveller),
                       $"Two humans and {bots} simulated villagers start with one human wolf");
            var wolf = netSeats[1];
            var civilian = netSeats[2];
            var wolfPose = netPoses[wolf];
            wolfPose.job = 0;
            wolfPose.marked = true;
            netPoses[wolf] = wolfPose;
            var civilianPose = netPoses[civilian];
            civilianPose.job = 0;
            civilianPose.marked = false;
            netPoses[civilian] = civilianPose;
            rivalTraveller = wolf;
            var door = worksites.Find(site => site.trade == 0).door;
            wolf.at = civilian.at = door;
            feet = localResident.at;
            room.Craft(1, WorkMessage.Begin);
            room.Craft(2, WorkMessage.Begin);
            room.Check(NetCrafting(1) && !NetCrafting(2),
                       "Concurrent Begin commands at the same door grant exactly one worktable");
            room.Craft(1, WorkMessage.Controls, CraftHeld.Pour);
            NetCraftFrame(now, .1f, false);
            room.Check(netWorkers[1].held == CraftHeld.Pour && netWorkers[1].progress.measure > 0,
                       "First worker owns the active oil pour");
            client.net = null;
            client.BeginWatch(false);
            client.AddSecondTraveller();
            client.ChangeTraveller();
            room.CheckCompanionRoomTab();
            client.BeginWork(client.worksites[0]);
            client.net = room.session;
            room.Project(2);
            room.Check(
                client.residents.Count == residents.Count && client.secondTraveller == null &&
                    client.watchHunter == null && !client.CraftOpen,
                "First room snapshot cleans a running offline watch, extra debug companion and open workbench");
            room.Check(!client.CraftOpen,
                       "Second client receives no puzzle or held-tool state for the occupied bench");
            client.net = null;
            client.netReceived = false;
            client.StageOfflineCouncil();
            client.net = room.session;
            room.Project(1);
            room.Check(!client.CouncilActive && !client.CouncilClearingOccupied && client.CouncilSeats.Count == 0,
                       "First room snapshot closes an offline council and clears its actors");
            room.Check(client.CraftOpen && client.work.measure > 0,
                       "Owning client receives its own unfinished puzzle");
            room.DropWorker();
            room.Check(!NetCrafting(1) && !netWorkers.ContainsKey(1) && netSeats.ContainsKey(1),
                       "Transport leave releases bench and held input immediately, retaining seat during grace");
            room.Craft(2, WorkMessage.Begin);
            room.Check(NetCrafting(2), "Second worker can enter immediately during first worker's resume window");
            room.ResumeWorker();
            room.Craft(1, WorkMessage.Begin);
            room.Check(!NetCrafting(1) && NetCrafting(2),
                       "Restored player cannot take over a replacement worker's puzzle");
            room.Craft(2, WorkMessage.Close);
            room.Craft(1, WorkMessage.Begin);
            room.Check(NetCrafting(1) && netWorkers[1].held == 0 && netWorkers[1].progress.measure == 0,
                       "After resume, reacquiring the free bench starts with no stale hold or progress");
            room.Craft(1, WorkMessage.Close);
            int stone = solidAltars[0];
            var site = wildMap.sites[stone].Point;
            var distant = site + new Vector2(1320, 0);
            wolf.at = site;
            civilian.at = distant;
            feet = localResident.at;
            var target = residents.Find(p => p != wolf && p != civilian);
            target.at = site + Vector2.right * 20;
            wolfPose = netPoses[wolf];
            wolfPose.wolf = true;
            wolfPose.morph = 1;
            wolfPose.runes = 2;
            netPoses[wolf] = wolfPose;
            Owner(wolf).bag.RestorePocket(0, FordItem.Crossbow, 1);
            Owner(wolf).bag.RestoreSelection(0);
            ClearHearthEffects();
            PlaceMark(wolf, civilian, FordItem.WispSalt, now, 20);
            LayWatchSnare(site + Vector2.down * 2, wolf, now);
            SprinkleFlour(site, wolf, now);
            ShootBolt(wolf, target, now);
            SpawnItem(FordItem.Bread, 9, site + Vector2.up * 2);
            SetTorchLit(torches[0], true);
            stones[stone].phase = StonePhase.Spent;
            stones[stone].since = now;
            bool SeesDroppedBread() => client.looseItems.Exists(x => x.kind == FordItem.Bread && x.count == 9);
            room.Project(2);
            var remote = client.NetResident(NetResidentId(wolf));
            room.AsControlledGuest(() =>
            {
                var view = client.VigilWatch();
                room.Check(view.Role == "villager" && view.Runes == 0 && !view.Transformed &&
                           view.Coins == Owner(civilian).coins && client.VigilWork().Order != null,
                           "Vigil bridge exposes only the receiving player's role, purse and card");
                room.Check(client.VigilFresh && client.VigilAccepts(view.Stamp),
                           "Vigil bridge accepts a current stamp on the owned guest");
                var stale = view.Stamp.Clone();
                ++stale.Round;
                room.Check(!client.VigilAccepts(stale), "Vigil bridge rejects an action from another watch");
                stale = view.Stamp.Clone();
                stale.Phase = "voting";
                room.Check(!client.VigilAccepts(stale), "Vigil bridge rejects an action across phases");
                stale = view.Stamp.Clone();
                ++stale.Revision;
                room.Check(!client.VigilAccepts(stale), "Vigil bridge rejects a future snapshot");
                var visible = client.VigilNearby();
                room.Check(!visible.People.Any(p => p.Ref == BeastHandle ||
                           p.Ref == client.NetResidentId(remote)) && !visible.Sites.Any(
                           s => s.Kind == "pickup" && s.Item == "Bread" && s.Quantity == 9),
                           "Vigil bridge removes hidden residents and distant dropped items");
                var last = client.vigilLastSnapshot;
                client.vigilLastSnapshot -= 2;
                room.Check(!client.VigilFresh && !client.VigilAccepts(view.Stamp),
                           "Vigil bridge fails closed while snapshots are stale");
                client.vigilLastSnapshot = last;
            });
            room.AsClient(() => room.Check(client.CanShowTravellerNickname(client.localResident) &&
                           !client.CanShowTravellerNickname(remote),
                       "Nickname labels do not expose a distant traveller"));
            room.Check(!client.netInSight.Contains(remote) && !client.NetActorWolf(remote) &&
                           client.Owner(remote).bag.Equipped == FordItem.None && !client.carriesWolfMark &&
                           client.runeCount == 0,
                       "Far civilian never receives the wolf's position, form, curse, rune count or held weapon");
            room.Check(client.hearthPrints.Count == 0 && client.watchSnares.Count == 0 &&
                           client.watchBolts.Count == 0 && client.dustCircles.Count == 0 && !SeesDroppedBread(),
                       "Outside observation radius no paw tracks, traps, bolt endpoints, flour or dropped items " +
                       "reach client");
            room.Check(client.stones[stone].phase == StonePhase.Dormant && !client.CraftBellSignal(out _, out _),
                       "Off-screen rune pickup produces no altar or hint for an ordinary civilian");
            room.Check(client.fauna.Count == fauna.FindAll(x => NetInRange(civilian.at, x.at)).Count,
                       "Wildlife projection contains only animals in this recipient's observation radius");
            Owner(wolf).wounded = true;
            bellUntil = craftTime + 20;
            room.Project(2);
            room.AsClient(() =>
                          {
                              bool clue = client.CraftBellSignal(out var point, out var label);
                              room.Check(clue && label == "Раненый" && point == wolf.at &&
                                             !client.IsWoundedResident(remote),
                                         "An active bell grants its distant rescue clue without disclosing the " +
                                         "wounded actor's identity");
                          });
            Owner(wolf).wounded = false;
            bellUntil = 0;
            civilian.at = site + Vector2.down * 40;
            room.Project(2);
            room.Check(client.NetActorWolf(remote) && client.netInSight.Contains(remote) &&
                           client.Owner(remote).bag.Equipped == FordItem.Crossbow,
                       "Approaching reveals the transformed resident in view");
            room.AsClient(() =>
            {
                // These fixture snapshots do not replay the motion stream.
                var prior = client.feet;
                client.feet = civilian.at;
                room.Check(!client.CanShowTravellerNickname(remote),
                           "The visible monster has no traveller nickname");
                var visible = client.VigilNearby();
                room.Check(visible.People.Any(p => p.Ref == BeastHandle) &&
                           !visible.People.Any(p => p.Ref == client.NetResidentId(remote)),
                           "The visible changed form has no civilian identifier in the bridge");
                client.feet = prior;
            });
            room.Check(client.hearthPrints.Count == 1 && client.hearthPrints[0].paw && client.watchBolts.Count == 1 &&
                           client.dustCircles.Count == 1 && client.watchSnares.Count == 1 && SeesDroppedBread() &&
                           client.stones[stone].phase == StonePhase.Spent,
                       "Tracks, both ends of the bolt, drops, trap, dust and the spent altar rehydrate on approach");
            Owner(wolf).wounded = true;
            room.Project(2);
            room.AsControlledGuest(() =>
            {
                var prior = client.feet;
                client.feet = civilian.at;
                var visible = client.VigilNearby();
                room.Check(visible.People.Any(p => p.Ref == BeastHandle && p.Wounded && p.Addressable.Count == 0) &&
                           !visible.People.Any(p => p.Ref == client.NetResidentId(remote)),
                           "A wound on a transformed figure is visible without a persistent patient handle");
                client.feet = prior;
            });
            Owner(wolf).wounded = false;
            civilian.at = distant;
            room.Project(2);
            room.Check(client.hearthPrints.Count == 0 && client.watchBolts.Count == 0 && !SeesDroppedBread(),
                       "Distant traces are removed again when leaving the observation region");
            civilian.at = torches[0].position + Vector2.right * 950;
            room.Project(2);
            room.Check(!client.torches[0].lit, "Distant lantern change is not delivered");
            civilian.at = torches[0].position;
            room.Project(2);
            room.Check(client.torches[0].lit, "Approaching restores the current lantern state");
            wolf.at = distant;
            room.Project(1);
            room.Check(client.carriesWolfMark && client.runeCount == 2 &&
                           client.stones[stone].phase == StonePhase.Spent,
                       "Wolf privately retains accurate altar guide, runes and form across the whole village");
            var civilianForm = netPoses[wolf];
            civilianForm.wolf = false;
            civilianForm.morph = 0;
            netPoses[wolf] = civilianForm;
            wolf.at = civilian.at = CouncilBellDoor;
            timeOfDay = .67f;
            feet = localResident.at;
            WithNetPeer(2, () => room.Check(TryRingCouncil(), "Human can ring the village bell"));
            WithNetPeer(1, () => room.Check(!TryRingCouncil(), "A second caller cannot replace the first"));
            room.Project(1);
            room.AsClient(() => room.Check(!client.VigilCouncil().CalledBySelf && client.VigilCouncil().Self > 0,
                              "The other guest enters the council without credit for the bell"));
            room.Project(2);
            room.AsClient(() => room.Check(client.VigilCouncil().CalledBySelf,
                              "The caller has an owner-only receipt at the phase transition"));
            room.AsClient(() => room.Check(client.CanShowTravellerNickname(remote) &&
                                          !string.IsNullOrWhiteSpace(client.VillageName(remote)),
                                           "A visible traveller in civilian form can display a public nickname"));
            councilPhase = CouncilPhase.Voting;
            SeatFor(wolf).ballot = 4;
            SeatFor(civilian).ballot = 2;
            room.Project(2);
            room.Check(client.SeatFor(remote).ballot != 4 && client.CouncilLocalSeat.ballot == 2 &&
                           client.SeatFor(remote).votes == 0,
                       "During voting each client sees its own ballot and a sealed receipt for the other");
            room.AsClient(() =>
            {
                var ballot = client.VigilCouncil();
                room.Check(ballot.CalledBySelf && ballot.Voted && ballot.OwnChoice == 3 &&
                           ballot.Seats.All(s => s.Votes == 0) &&
                           client.VigilNearby().People.Count == 0,
                           "Vigil voting exposes only the owner's choice and no hidden tally or exploration");
                client.SeatFor(remote).ballot = 7;
                room.Check(ballot.Equals(client.VigilCouncil()),
                           "Changing another seat's unannounced vote leaves the entire council view unchanged");
            });
            room.Check(CouncilSeats.Count == residents.Count && CouncilSeats.FindAll(s => s.isTraveller).Count == 2,
                       "Council includes both humans and " + bots + " NPCs with independent ballots");
        }
        private void VerifyExpiredHunter(RoomProjectionCheck room, FordVillage client)
        {
            room.Admit(3);
            NetStartWatch();
            var wolf = netSeats[1];
            var neighbour = netSeats[2];
            foreach (var p in netSeats.Values)
            {
                var role = netPoses[p];
                role.marked = p == wolf;
                netPoses[p] = role;
            }
            rivalTraveller = wolf;
            int wolfId = NetResidentId(wolf);
            int formerTrade = (netHomeTrades[wolfId - 1] + 2) % 6;
            float now = Time.timeSinceLevelLoad;
            timeOfDay = .9f;
            var pose = netPoses[wolf];
            pose.job = formerTrade;
            pose.runes = 2;
            pose.wolf = true;
            pose.morph = .45f;
            pose.facing = Vector2.left;
            pose.action = library["Wolf"].Find("LungeWest");
            pose.actionAt = now - 10;
            netPoses[wolf] = pose;
            wolf.at = neighbour.at + Vector2.left * 12;
            Owner(wolf).lungeReady = now + 1.1f;
            room.DropWorker();
            room.Check(netSeats.ContainsKey(1) && watchHunter == null && rivalTraveller == wolf,
                       "Transport loss reserves the human wolf during the reconnect window");
            room.Admit(1);
            room.Check(netPoses[wolf].morph == .45f && netPoses[wolf].runes == 2 && NetActorTrade(wolf) == formerTrade,
                       "A returning wolf resumes its original seat, civilian job, runes and transformation progress");
            room.DropWorker();
            NetExpire(1);
            room.Check(watchHunter == wolf && rivalTraveller == null && hunterRunes == 2 && hunterIsWolf &&
                       hunterCivilian == library[Professions[formerTrade]], "Expired wolf transfers curse, current form, runes and profession to AI");
            room.Project(2);
            var remote = client.NetResident(wolfId);
            room.Check(client.NetPeerOf(remote) == 0 && client.NetActorWolf(remote) &&
                       Mathf.Abs(client.netPoses[remote].morph - .45f) < .03f && client.netPoses[remote].action == null,
                       "AI takeover projects the in-progress transformation without replaying expired human actions");
            room.Check(hunterStrike >= now + 1 && !netPoses.ContainsKey(wolf),
                       "AI keeps the existing lunge cooldown and relinquishes the human animation record");
            hunterTransform = now - 5;
            hunterStrike = 0;
            StepWatchHunter(now, .01f);
            room.Project(2);
            room.Check(client.netPoses[remote].morph == 1 && client.netPoses[remote].action?.name.StartsWith("Lunge") == true,
                       "Nearby clients receive the AI wolf's completed form and current attack animation");
            EndWatch(Vigil.WolfWins, "Проверка дозора");
            NetStartWatch();
            neighbour.at = wolf.at + Vector2.right * 12;
            room.Project(2);
            int homeTrade = netHomeTrades[wolfId - 1];
            room.Check(watchHunter == null && !NetActorWolf(wolf) && wolf.role == library[Professions[homeTrade]] &&
                       NetActorTrade(wolf) == homeTrade && netSeats.ContainsValue(rivalTraveller),
                       "Rematch returns the former AI hunter to its original civilian art and selects a connected wolf");
            room.Check(client.NetPeerOf(remote) == 0 && !client.NetActorWolf(remote) && remote.role.name == Professions[homeTrade] &&
                       client.netPoses[remote].morph == 0 && client.netPoses[remote].action == null,
                       "The former wolf renders as an ordinary village NPC with no attack or transformation on the new watch");
            neighbour.at = wolf.at + Vector2.right * 980;
            room.Project(2);
            room.Check(!client.netInSight.Contains(remote) && !remote.figure.enabled, "Former hunter uses normal NPC visibility outside observation range");
            EndWatch(Vigil.VillageWins, "Дозор окончен");
            Owner(wolf).bag.RestorePocket(2, FordItem.Crossbow, 1);
            Owner(wolf).lungeReady = now + 10;
            room.Admit(1);
            room.Project(1);
            room.Check(netSeats[1] == wolf && !client.carriesWolfMark && client.runeCount == 0 && !client.wolfForm &&
                       client.profession == 0 && client.Bag.Total(FordItem.Crossbow) == 0 && client.Owner(remote).lungeReady <= now + .01f,
                       "A new participant reusing the expired seat receives fresh civilian gear, controls and private state");
            NetStartWatch();
            int markedPeer=NetPeerOf(rivalTraveller);
            room.DropWorker(markedPeer);
            EndWatch(Vigil.VillageWins,"Дозор окончен");
            NetExpire(markedPeer);
            room.Admit(markedPeer);
            room.Project(markedPeer);
            room.Check(rivalTraveller==null && !client.carriesWolfMark && !client.wolfForm,
                       "Lease expiry after a completed watch releases the secret role before another participant takes that seat");
            NetStartWatch();
            markedPeer=NetPeerOf(rivalTraveller);
            var lastHost=rivalTraveller;
            var lastPose=netPoses[lastHost];
            lastPose.wolf=true; lastPose.morph=1; netPoses[lastHost]=lastPose;
            room.DropWorker(markedPeer); NetExpire(markedPeer);
            EndWatch(Vigil.WolfWins,"Дозор окончен");
            room.Admit(markedPeer); room.Project(markedPeer);
            room.Check(watchHunter==null && !client.carriesWolfMark && !client.wolfForm && !NetActorWolf(lastHost),
                       "Joining an AI hunter's vacant seat between watches restores a civilian before the rematch");
        }

        private void VerifyWorldResume(RoomProjectionCheck room, FordVillage client)
        {
            room.Check(StudyStreams.Open(true, "0", "211", 1) == null &&
                       StudyStreams.Open(false, "1", "211", 1) == null &&
                       StudyStreams.Open(true, "1", null, 1) == null,
                       "A study seed requires an explicitly local authority with an operator seed");
            var series = StudyStreams.Open(true, "1", "211", 1);
            var replica = StudyStreams.Open(true, "1", "211", 1);
            for (int i = 0; i < 16; i++)
            {
                series.Get(Draw.Workshop, 2).Next();
                series.Get(Draw.Council).Next();
            }
            room.Check(series.Get(Draw.Roles).Next() == replica.Get(Draw.Roles).Next() &&
                       series.Get(Draw.Order, 2).Next() == replica.Get(Draw.Order, 2).Next() &&
                       series.Get(Draw.Workshop, 3).Next() == replica.Get(Draw.Workshop, 3).Next() &&
                       series.Get(Draw.Patrol, 1).Next() == replica.Get(Draw.Patrol, 1).Next(),
                       "Extra workshop and council draws cannot shift roles, orders, other seats or patrols");
            room.Check(series.Get(Draw.Altar).Next() != StudyStreams.Open(true, "1", "211", 2).Get(Draw.Altar).Next() &&
                       series.Get(Draw.Sky).Next() != StudyStreams.Open(true, "1", "212", 1).Get(Draw.Sky).Next(),
                       "A rematch and a changed study seed sample a new world");
            room.Check(FordNetSession.Active == room.session,
                       "Entering the Ford scene creates one networking entry point in Play Mode");
            NetStartWatch();
            room.Check(netRound == 1 && WatchRunning && !bridgeMended,
                       "New watch starts authoritative and bridge begins broken");
            var wolf = netSeats[1];
            var civilian = netSeats[2];
            rivalTraveller = wolf;
            var wolfPose = netPoses[wolf];
            wolfPose.marked = true;
            wolfPose.runes = 3;
            wolfPose.wolf = true;
            wolfPose.morph = 1;
            netPoses[wolf] = wolfPose;
            var civilianPose = netPoses[civilian];
            civilianPose.marked = false;
            civilianPose.runes = 0;
            netPoses[civilian] = civilianPose;
            civilian.at = wildMap.sites[solidAltars[0]].Point;
            wolf.at = civilian.at + Vector2.right * 20;
            float t = Time.timeSinceLevelLoad;
            timeOfDay = .88f;
            nightWeather = NightWeather.Blizzard;
            watchDay = 3;
            SetTorchLit(torches[0], true);
            int chosenStone = solidAltars[0];
            stones[chosenStone].phase = StonePhase.Spent;
            stones[chosenStone].since = t;
            LayWatchSnare(civilian.at + Vector2.left * 7, civilian, t);
            SprinkleFlour(civilian.at + Vector2.right * 8, civilian, t);
            // The separate salt test at spawn can be outside the chosen
            // altar's interest radius. Leave a local track for this fixture.
            WritePrint(wolf, wolf.at, Vector2.down, FordItem.Flour, t);
            ShootBolt(civilian, wolf, t);
            Owner(wolf).bag.RestorePocket(0, FordItem.Crossbow, 1);
            Owner(wolf).bag.RestoreSelection(0);
            Owner(civilian).bag.RestorePocket(0, FordItem.WispSalt, 2);
            Owner(civilian).bag.RestoreSelection(0);
            var altar = civilian.at;
            civilian.at = flatView.StartAt;
            wolf.at = civilian.at + Vector2.right * 8;
            var distant = residents.First(p => p != civilian && p != wolf);
            var previous = distant.at;
            distant.at = civilian.at + Vector2.right * 950;
            Owner(civilian).focus = wolf;
            WithNetPeer(2, () => room.Check(NetMayAct(2) && CanHold(civilian) &&
                                            IsValidFocus(wolf, UseRadius(FordItem.WispSalt), FordItem.WispSalt),
                                            "A second reachable target is already focused before testing stale input"));
            void SendSalt(int requested)
            {
                using var reader = new BinaryReader(new MemoryStream(BitConverter.GetBytes((ushort)requested)));
                WithNetPeer(2, () => NetAction(2, NetUse, reader));
            }
            SendSalt(NetResidentId(distant));
            SendSalt(ushort.MaxValue);
            room.Check(Owner(civilian).bag.Total(FordItem.WispSalt) == 2 && Owner(wolf).markEnd <= t,
                       "An invalid or distant explicit target never redirects to the previous focus");
            distant.at = previous;
            SendSalt(NetResidentId(wolf));
            room.Check(Owner(civilian).bag.Total(FordItem.WispSalt) == 1 && Owner(wolf).markEnd > t,
                       "An explicit valid target still receives the mark through the online command");
            Owner(civilian).bag.RestorePocket(0, FordItem.WispSalt, 2);
            Owner(civilian).bag.RestoreSelection(0);
            civilian.at = altar;
            wolf.at = civilian.at + Vector2.right * 950;
            bridgeMended = true;
            worksites[0].orders = 2;
            worksites[0].ready = t + 15;
            netNotices[1] = ("Секрет оборотня", t + 2);
            netNotices[2] = ("Личная сумка", t + 2);
            room.Project(2);
            var seenWolf = client.NetResident(NetResidentId(wolf));
            var seenCivilian = client.NetResident(NetResidentId(civilian));
            room.Check(!client.carriesWolfMark && client.rivalTraveller == null && client.runeCount == 0 &&
                           client.Owner(seenCivilian).bag.Count(0) == 2 &&
                           client.Owner(seenCivilian).bag.Equipped == FordItem.WispSalt,
                       "Civilian receives only own curse/inventory and selected item");
            room.Check(!client.NetActorWolf(seenWolf) && !seenWolf.figure.enabled &&
                           client.Owner(seenWolf).bag.Equipped == FordItem.None &&
                           !client.netInSight.Contains(seenWolf),
                       "Far wolf has no public position, portrait form, weapon or visible drawing");
            room.Check(client.runeMessage == "Личная сумка", "Personal action feedback remains private");
            room.Check(client.timeOfDay == timeOfDay && client.nightWeather == NightWeather.Blizzard &&
                           client.watchDay == 3,
                       "Clock, current day and storm state rehydrate");
            room.Check(client.bridgeMended && client.worksites[0].orders == 2 && client.worksites[0].ready > t + 14,
                       "Bridge, completed and cooling workshops rehydrate");
            room.Check(client.torches[0].lit == NetInRange(civilian.at, torches[0].position) &&
                           client.stones[chosenStone].phase == StonePhase.Spent,
                       "Torch and spent rune agree after connection");
            room.Check(client.watchSnares.Count == 1 && client.dustCircles.Count == 1 &&
                           client.watchBolts.Count == 1 && client.hearthPrints.Exists(p => p.kind == FordItem.Flour) &&
                           client.hearthPrints.Count == hearthPrints.FindAll(p => p.kind != FordItem.None &&
                               NetInRange(civilian.at, p.at)).Count,
                       "Snare, flour, moving bolt and tracks reconstruct from current authority");
            room.Check(client.fauna.Count == fauna.FindAll(x => NetInRange(civilian.at, x.at)).Count,
                       "Live wildlife identities reconstruct without local duplicates");
            room.Check(client.looseItems.Count == looseItems.FindAll(x => NetInRange(civilian.at, x.at)).Count,
                       "Dropped tools rehydrate");
            wolf.at = civilian.at + Vector2.right * 9;
            room.Project(2);
            room.Check(client.NetActorWolf(seenWolf) && client.netInSight.Contains(seenWolf) &&
                           seenWolf.figure.enabled && client.Owner(seenWolf).bag.Equipped == FordItem.Crossbow,
                       "Nearby visible wolf enters interest with equipped item");
            ClearHearthEffects();
            SetTorchLit(torches[0], false);
            room.Project(2);
            room.Check(client.hearthPrints.Count == 0 && client.watchBolts.Count == 0 &&
                           client.dustCircles.Count == 0 && client.watchSnares.Count == 0 && !client.torches[0].lit,
                       "Expired world effects and quenched torch disappear on all remaining peers");
            // Reconnect from wolf new scene as owner. Its private fields are restored by wolf complete first
            // snapshot.
            client.netReceived = false;
            room.Project(1);
            room.Check(client.carriesWolfMark && client.runeCount == 3 && client.wolfForm &&
                           client.Bag.Equipped == FordItem.Crossbow,
                       "Fresh owner reconnect restores own three runes, form and selected gear");
            room.Check(client.Owner(seenCivilian).bag.Equipped == FordItem.WispSalt &&
                           client.runeMessage == "Секрет оборотня",
                       "Reconnect shows another villager's public tool and owner's own notice");
            wolfPose.wolf = false;
            wolfPose.morph = 0;
            netPoses[wolf] = wolfPose;
            netNotices.Clear();
            civilian.at = torches[0].position;
            SetTorchLit(torches[0], true);
            timeOfDay = .9f;
            for (int i = 0; i < 33; i++)
                NetAuthorityFrame(t, .1f);
            room.Check(Owner(civilian).bag.Active == -1, "Authority stows the item after warming at a lit torch");
            vigil = Vigil.WolfWins;
            NetStartWatch();
            room.Check(netRound == 2 && !bridgeMended && worksites[0].orders == 0 && worksites[0].ready == 0 &&
                           !torches[0].lit && watchDay == 1 && councilBays.Count == 1 && !councilBays[0].bones &&
                           councilBays[0].exile == null,
                       "Replay rebuilds progression, cooldowns, unlit fixtures, first day and empty scaffold");
            room.Check(netPoses[netSeats[1]].runes == 0 && netPoses[netSeats[2]].runes == 0 &&
                           !netPoses[netSeats[1]].wolf && !netPoses[netSeats[2]].wolf && !Owner(civilian).wounded &&
                           !Owner(civilian).lost,
                       "Replay resets transformations, old runes and incapacitation");
            room.Project(2);
            room.Check(EmptyStart() && client.EmptyStart(),"A rematch clears both authoritative and replicated inventory");
            room.Check(client.netRound == 2 && !client.bridgeMended && client.timeOfDay == .30f &&
                           client.councilBays[0].exile == null,
                       "Connected observer joins the new epoch and applies a clean world snapshot");
            room.Check(room.Snapshots >= 5, "Repeated full snapshots applied successfully to a separate Unity scene");
        }
    }
}
#endif
