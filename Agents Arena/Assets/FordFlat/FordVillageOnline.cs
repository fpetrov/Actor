using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.SceneManagement;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private FordNetSession net;
        private readonly Dictionary<int, Resident> netSeats = new();
        private readonly Dictionary<Resident, TravellerPose> netPoses = new();
        private readonly HashSet<Resident> netInSight=new();
        // Max zoom is 5.8 world units. Cover the longest diagonal on ultrawide displays,
        // plus camera lead, while withholding live poses on the far side of the valley.
        private static readonly float NetSightRadius=560;
        private static bool NetInRange(Vector2? observer,Vector2 point) =>
            !observer.HasValue || (observer.Value-point).sqrMagnitude<=NetSightRadius*NetSightRadius;
        private Vector2? NetViewpoint(Resident actor) => ResidentFallen(actor) ? (Vector2?)null : actor.at;
        private bool NetObservable(Resident observer,Resident actor) => observer!=null && actor!=null &&
            NetInRange(NetViewpoint(observer),actor.at);
        private readonly List<Vector2> netHomes = new();
        private readonly List<int> netHomeTrades = new();
        private readonly Dictionary<int, (float at, int count)> netPacketBudget = new();
        private readonly Dictionary<int, int> netLastCommand = new();
        private readonly MemoryStream netBuffer = new(4096);
        // Unity's Mono BinaryWriter.Write(float) allocates a byte array per
        // field. Write the same IEEE-754 bits via the little-endian int path.
        private sealed class StateWriter : BinaryWriter
        {
            public StateWriter(Stream stream) : base(stream, Encoding.UTF8, true) { }
            public override void Write(float value) => base.Write(BitConverter.SingleToInt32Bits(value));
        }
        private BinaryWriter netWriter;
        private int netRound, netSerial, netLocalSequence, netSnapshotSequence, netBaseCount;
        private bool netReceived, netStartedHere;
        private float netNextState;
        private readonly Dictionary<int,(string text,float until)> netNotices=new();
        private readonly HashSet<int> netUrgent=new();
        private readonly float[] netLastSent=new float[9];
        private int netActingPeer;
        private const byte NetStart = 1, NetSelect = 2, NetMoveSlot = 3, NetDrop = 4,
            NetPickup = 5, NetUse = 6, NetInteract = 7, NetRescue = 8, NetTransform = 9,
            NetTorch = 10, NetRing = 11, NetSpeak = 12, NetVote = 13, NetTrade = 14, NetCouncilReady = 15;
        private bool NetAuthority => net && net.IsAuthority;
        private bool NetGuest => net && !net.IsAuthority && netReceived;
        private bool WaitingForOnlineWorld(FordNetSession s) => s && !s.IsAuthority &&
            (s.IsClientReady ? !netReceived : s.Busy || !string.IsNullOrEmpty(s.RoomCode));
        private void UpdateWaitingMenu(FordNetSession s)
        {
            float scale=HudScale;
            HandleOnlineMenu(s,HudSurface.width/scale,HudSurface.height/scale,Keyboard.current,Mouse.current);
            ForgetHudPress();
        }
        private int NetLocalPeer => net ? net.LocalPeer : 0;
        private Resident NetResident(int id) => id > 0 && id <= residents.Count ? residents[id-1] : null;
        private int NetResidentId(Resident p) => p == null ? 0 : residents.IndexOf(p)+1;
        private int NetPeerResident(int peer) => netSeats.TryGetValue(peer,out var p) ? NetResidentId(p) : -1;
        private int NetPeerOf(Resident p)
        {
            foreach(var pair in netSeats) if (pair.Value==p) return pair.Key;
            return 0;
        }
        private bool NetIsHuman(Resident p) => NetPeerOf(p)>0;
        private int NetActorTrade(Resident p) => p!=null && netPoses.TryGetValue(p,out var pose) ? pose.job :
            Mathf.Clamp(Array.IndexOf(Professions,(p!=null && p==watchHunter ? hunterCivilian:p?.role)?.name),0,5);
        private void NetCivilianArt(Resident person,int trade)
        {
            person.role=library[Professions[trade]];
            person.winter=library[person.role.name+"Winter"];
        }
        private bool NetActorWolf(Resident p) => p!=null && (p==watchHunter ? hunterIsWolf :
            netPoses.TryGetValue(p,out var pose) && pose.wolf);
        private bool NetMorphing(Resident p) => p!=null && netPoses.TryGetValue(p,out var pose) && (pose.wolf ? pose.morph<1 : pose.morph>0);
        private bool NetMotionSuppressed(Resident p) => !p.figure.enabled || ResidentFallen(p) || IsIncapacitated(p) || IsBatFlying(p) ||
            CouncilClearingOccupied || NetMorphing(p) || netPoses.TryGetValue(p,out var pose) &&
            pose.action!=null && Time.timeSinceLevelLoad-pose.actionAt<pose.action.length;
        private const float TravellerSpeed = 78f, ChangedSpeed = 94f;
        private float NetActorSpeed(Resident p) => p==null || WatchFinished || CouncilActive || !ResidentCanAct(p) ||
            NetMorphing(p) || NetCrafting(NetPeerOf(p)) ? 0 : (NetActorWolf(p) ? ChangedSpeed : TravellerSpeed)*ResidentMovementScale(p);
        private bool NetMayAct(int peer) => netSeats.TryGetValue(peer,out var p) && ResidentCanAct(p) && !CouncilActive &&
            !WatchFinished && !NetMorphing(p);

        private void BindNetPose(Resident p, TravellerPose pose)
        {
            localResident=p; player=p.figure; feet=p.at; profession=pose.job; runeCount=pose.runes;
            carriesWolfMark=pose.marked; wolfForm=pose.wolf; morph=pose.morph; gaitTime=pose.gait; idleTime=pose.idle;
            worldHeading=pose.facing; heading=pose.heading??"South"; action=pose.action; actionStart=pose.actionAt;
        }
        // Socket ownership selects the participant. Distances, satchels and focus are resolved in that seat's context.
        private void WithNetPeer(int peer,Action command)
        {
            if (!netSeats.TryGetValue(peer,out var p)) return;
            var origin=localResident; var old=CaptureTraveller(); var oldFeet=feet;
            int previousPeer=netActingPeer; netActingPeer=peer;
            var pose=netPoses[p];
            var gait=Gait(NetResidentId(p));
            if (gait.placed && gait.face.sqrMagnitude>0) { pose.facing=gait.face; pose.heading=p.facing; }
            BindNetPose(p,pose);
            try { command(); netPoses[p]=CaptureTraveller(); p.at=feet; }
            finally
            {
                netActingPeer=previousPeer; BindNetPose(origin,origin==p?netPoses[p]:old);
                if (origin!=p) feet=oldFeet;
            }
        }
        private void NetEnsureResident(int id)
        {
            while (residents.Count<id)
            {
                int job=residents.Count%6;
                var drawing=library[Professions[job]]; var clip=drawing.Find("IdleSouth");
                var p=AddResident(drawing,Place("Путник",clip.frames[0],flatView.StartAt,0,false),null,flatView.StartAt);
                netHomes.Add(p.at); netHomeTrades.Add(job); Owner(p);
            }
        }
        private void NetJoin(int peer,string displayName)
        {
            if (!NetAuthority || peer<=0 || peer>8) return;
            // A resumed seat may have a fresh command counter after restarting its application.
            netLastCommand.Remove(peer); netPacketBudget.Remove(peer);
            if (netSeats.TryGetValue(peer, out var returning))
            {
                if (ears.TryGetValue(returning, out var book)) book.written = book.serial;
                netNextState=0;
                return;
            }
            int id=peer==1 ? netBaseCount : peer<=netBaseCount ? peer-1 : peer;
            NetEnsureResident(id);
            var p=NetResident(id); netSeats.Add(peer,p);
            if(!WatchRunning && p==watchHunter) { watchHunter=null; hunterIsWolf=hunterMoving=false; }
            netPoses[p]=new TravellerPose {job=(peer-1)%6,heading="South",facing=Vector2.up};
            p.at=DropSpot(flatView.StartAt,new Vector2(peer%3-1,(peer/3)%3-1),8+2*peer);
            NetCivilianArt(p,(peer-1)%6);
            if(pocketOwners.TryGetValue(p,out var previous) && previous.hand) Destroy(previous.hand.gameObject);
            pocketOwners.Remove(p);
            if (p==localResident || !NetIsHuman(localResident)) BindNetPose(p,netPoses[p]);
            Owner(p); netNextState=0;
        }
        private void NetExpire(int peer)
        {
            if (!NetAuthority || !netSeats.TryGetValue(peer,out var p)) return;
            var pose=netPoses[p];
            ForgetVillageJob(p);
            ears.Remove(p);
            netPoses.Remove(p);
            netSeats.Remove(peer); netLastCommand.Remove(peer); netPacketBudget.Remove(peer); netUrgent.Remove(peer); netNotices.Remove(peer);
            var seat=SeatFor(p); if(seat!=null) seat.isTraveller=false;
            if (p==rivalTraveller && WatchRunning)
            {
                watchHunter=p; hunterCivilian=library[Professions[pose.job]]; hunterRunes=pose.runes;
                hunterIsWolf=pose.wolf;
                hunterTransform=Time.timeSinceLevelLoad-(pose.wolf ? pose.morph : 1-pose.morph)*hunterCivilian.Find("Transform").length;
                hunterLastLunge=pose.action!=null && pose.action.name.StartsWith("Lunge",StringComparison.Ordinal) ? pose.actionAt : -1000;
                hunterStrike=Owner(p).lungeReady; hunterGait=pose.gait;
                hunterDirection=pose.facing; rivalTraveller=null; hunterRepath=0; hunterWaypoint=0; hunterPath.Clear();
            }
            else
            {
                if(p==rivalTraveller) rivalTraveller=null;
                NetCivilianArt(p,pose.job);
            }
            if(p==localResident)
                foreach(int connected in net.Peers)
                    if(netSeats.TryGetValue(connected,out var active)) { BindNetPose(active,netPoses[active]); break; }
            netNextState=0;
        }
        private void NetForget()
        {
            if(net) { net.PeerJoined-=NetJoin; net.PeerLeft-=NetReleaseBench; net.PeerExpired-=NetExpire; net.Command-=NetReceiveCommand; net.State-=NetReceiveState; }
            NetStopMovement(); net=null;
        }
        private bool OnlineFrame(float time,float dt)
        {
            var s=FordNetSession.Active;
            if(!s || !s.IsAuthority && !s.IsClientReady)
            {
                if (vigilBridge != null) StopVigilControl();
                if(WaitingForOnlineWorld(s))
                {
                    if(netReceived) { netReceived=false; NetStopMovement(); }
                    UpdateWaitingMenu(s); return true;
                }
                if (netStartedHere)
                {
                    NetForget(); netStartedHere=false; netReceived=false;
                    ReloadVillageScene(); return true;
                }
                return false;
            }
            if(net!=s)
            {
                net=s; netStartedHere=true;
                netBaseCount=residents.Count;
                foreach(var p in residents) { netHomes.Add(p.at); netHomeTrades.Add(NetActorTrade(p)); }
                netWriter=new StateWriter(netBuffer);
                net.PeerJoined+=NetJoin; net.PeerLeft+=NetReleaseBench; net.PeerExpired+=NetExpire;
                net.Command+=NetReceiveCommand; net.State+=NetReceiveState;
                if(NetAuthority) foreach(int peer in net.Peers) NetJoin(peer,net.GetName(peer));
            }
            if(NetAuthority)
            {
                NetAuthorityFrame(time,dt);
                bool periodic=time>=netNextState;
                if(periodic || netUrgent.Count>0)
                {
                    if(periodic) netNextState=time+.125f;
                    ++netSerial;
                    foreach(int peer in net.Peers)
                    {
                        if(!netSeats.ContainsKey(peer) || !periodic && (!netUrgent.Contains(peer) || time-netLastSent[peer]<.05f)) continue;
                        NetSendState(peer); netLastSent[peer]=time; netUrgent.Remove(peer);
                    }
                }
                return true;
            }
            if(!netReceived) { UpdateWaitingMenu(s); return true; }
            NetClientFrame(time,dt); return true;
        }
        private void NetStartWatch()
        {
            if(net.Peers.Length<2 || WatchRunning) return;
            BeginStudy();
            var roles = study?.Get(Draw.Roles) ?? councilRandom;
            NetStopMovement(); NetResetCraft(); FinishCouncilClearing(); NetClearMemorials();
            ResetVillageJobs();
            vampireNight=roles.Next(2)==0;
            batDestination=-1;
            foreach (var site in worksites) { site.orders=site.flour=0; site.ready=0; }
            bridgeMended=false; bellUntil=0;
            foreach (var cell in bridgeTrail) trail[cell.index]=0;
            SetDrawing(bridgeArt,library["RepairBridge"].Find("Broken").frames[0]);
            ResetCouncil(); ResetSatchelRound(); netNotices.Clear(); watchJobs=0; watchDay=1; watchHunter=null; secondTraveller=null;
            hunterIsWolf=hunterMoving=false; hunterRunes=hunterWaypoint=0; hunterPath.Clear();
            hunterLastLunge=hunterTransform=-1000; hunterStrike=hunterGait=hunterRepath=0;
            int[] connected=study == null ? net.Peers : net.Peers.OrderBy(peer => peer).ToArray();
            rivalTraveller=netSeats[connected[roles.Next(connected.Length)]];
            foreach(var p in residents)
            {
                if(NetIsHuman(p)) p.at=DropSpot(flatView.StartAt,Vector2.right,NetPeerOf(p)*3);
                else
                {
                    int home=NetResidentId(p)-1;
                    p.at=netHomes[home]; NetCivilianArt(p,netHomeTrades[home]);
                    SetDrawing(p.figure,p.role.Find("IdleSouth").frames[0]);
                }
                var a=Owner(p); a.home=a.destination=a.lastStep=p.at;
                p.figure.color=Color.white; p.figure.enabled=true;
            }
            foreach(var pair in netSeats)
            {
                var p=pair.Value; int job=NetActorTrade(p);
                netPoses[p]=new TravellerPose {job=job,marked=p==rivalTraveller,heading="South",facing=Vector2.up};
                NetCivilianArt(p,job);
            }
            if (netPoses.TryGetValue(localResident,out var local)) BindNetPose(localResident,local);
            foreach(var stone in stones) { stone.phase=StonePhase.Dormant; stone.debris=false; if(stone.figure) stone.figure.enabled=false; if(stone.remains) stone.remains.enabled=false; }
            RaiseStones(); IndexSolidAltars();
            foreach(var fixture in torches) SetTorchLit(fixture,false);
            vigil=Vigil.OnWatch; timeOfDay=WatchStart; watchResult=""; ++netRound;
            ResetMarketRound();
            net.SetRoundStarted(true); netNextState=0;
        }
        private void NetClearMemorials()
        {
            foreach(var b in councilBays) foreach(var ink in new[]{b.floor,b.east,b.west,b.beam,b.lever,b.memory})
                if(ink) { ink.enabled=false; Destroy(ink.gameObject); }
            councilBays.Clear(); AddCouncilBay();
        }
        private void NetSendCommand(byte opcode,Action<BinaryWriter> arguments=null)
        {
            if(!NetGuest || !net.IsClientReady) return;
            netBuffer.SetLength(0); netWriter.Write(opcode); netWriter.Write(netRound); netWriter.Write(++netLocalSequence);
            arguments?.Invoke(netWriter);
            net.SendCommand(netBuffer.GetBuffer(),true,(int)netBuffer.Length);
        }
        private void NetReceiveCommand(int peer,byte[] data,int length)
        {
            if(!NetAuthority || !netSeats.ContainsKey(peer) || length<9 || length>1024) return;
            float time=Time.realtimeSinceStartup;
            netPacketBudget.TryGetValue(peer,out var quota);
            if(time-quota.at>=1) quota=(time,0);
            netPacketBudget[peer]=(quota.at,quota.count+1);
            if(quota.count>=90) return;
            using var stream=new MemoryStream(data,0,length,false); using var r=new BinaryReader(stream);
            var op=r.ReadByte(); if(r.ReadInt32()!=netRound) return;
            int seq=r.ReadInt32();
            if(netLastCommand.TryGetValue(peer,out int last) && seq<=last) return;
            netLastCommand[peer]=seq;
            try
            {
                if(op==NetStart) { if(!WatchRunning) net.AuthorizeWatchStart(peer,NetStartWatch); }
                else if(op==40) NetCraftCommand(peer,r);
                else WithNetPeer(peer,()=>NetAction(peer,op,r));
                // Voice uses the normal reliable snapshot cadence. A forced
                // extra world revision would announce activity to other seats.
                if(op!=NetSpeak) netUrgent.Add(peer);
            }
            catch(IOException) { return; }
            catch(FormatException) { return; }
        }
        private void NetAction(int peer,byte op,BinaryReader r)
        {
            if(op==NetSpeak) { ReceiveSpeech(r); return; }
            if(CouncilActive)
            {
                if(op==NetVote) CouncilVote(r.ReadSByte());
                else if(op==NetCouncilReady) SetCouncilReady(r.ReadBoolean(),r.ReadUInt16());
                return;
            }
            if(!NetMayAct(peer) || NetCrafting(peer)) return;
            float now=Time.timeSinceLevelLoad;
            switch(op)
            {
                case NetTrade:
                    if(!WatchRunning) { profession=(profession+1)%6; localResident.role=library[Professions[profession]]; localResident.winter=library[localResident.role.name+"Winter"]; }
                    break;
                case NetBatFlight: StartBatFlight(r.ReadByte()); break;
                case NetMarketCommand: ApplyMarket((MarketOperation)r.ReadByte(), r.ReadByte()); break;
                case NetRing: TryRingCouncil(); break;
                case NetSelect: SelectItemSlot(r.ReadByte()); break;
                case NetMoveSlot: MoveItemSlot(r.ReadByte(),r.ReadByte()); break;
                case NetDrop: DropItemSlot(r.ReadByte(),r.ReadBoolean()); break;
                case NetPickup: PickUpItem(); break;
                case JobCommand: NetVillageJobCommand(r); break;
                case NetUse:
                    int requested=r.ReadUInt16();
                    var bag=Owner(localResident);
                    float radius=UseRadius(bag.bag.Equipped);
                    if(requested!=0 && radius>0)
                    {
                        // A moving target can leave range in transit. Never redirect
                        // an explicit use to the previous focus or a bystander.
                        var focus=NetResident(requested);
                        if(!IsValidFocus(focus,radius,bag.bag.Equipped)) return;
                        bag.focus=focus;
                    }
                    UseActiveItem(); break;
                case NetRescue:
                    if (TryRescueNearby()) { action=CurrentBody.Find(wolfForm?"Idle"+heading:"Rescue"); actionStart=now; }
                    break;
                case NetInteract:
                    FindStones();
                    if(carriesWolfMark && !wolfForm && nearbyStone>=0 && runeCount<3)
                    {
                        stones[nearbyStone].phase=StonePhase.Spent; stones[nearbyStone].since=now; runeCount++;
                        RememberCouncilWitness(localResident,CouncilSight.Rune);
                    }
                    else
                    {
                        action=CurrentBody.Find(wolfForm?"Lunge"+heading:"Work"); actionStart=now;
                        if(wolfForm) WolfStrikeResident();
                    }
                    break;
                case NetTransform:
                    if(carriesWolfMark && !wolfForm && MoonIsUp && runeCount==3)
                    { RememberCouncilWitness(localResident,CouncilSight.Change); wolfForm=true; runeCount=0; action=null; }
                    break;
                case NetTorch:
                    Fixture close=null; float best=900;
                    foreach(var t in torches) { float distance=((Vector2)t.position-feet).sqrMagnitude; if(distance<=best) { best=distance; close=t; } }
                    if(close!=null && (close.lit || !WatchRunning || TakeItem(FordItem.Oil,1))) SetTorchLit(close,!close.lit);
                    break;
            }
        }
        private void NetAuthorityFrame(float time,float dt)
        {
            AdvanceBatFlights(time);
            if(CouncilActive) StepCouncil(dt);
            NetCraftFrame(time,dt,false);
            if(!CouncilActive && !WatchFinished)
            {
                float old=timeOfDay; AdvanceDay(dt,false);
                if(old<WatchDawn && timeOfDay>=WatchDawn)
                {
                    ResolveWatchDawn(); NewRuneDay(time);
                    foreach(var pair in netSeats) { var p=netPoses[pair.Value]; p.runes=0; p.wolf=false; netPoses[pair.Value]=p; }
                }
                foreach(var pair in netSeats)
                {
                    var p=pair.Value; var pose=netPoses[p];
                    pose.morph=Mathf.MoveTowards(pose.morph,pose.wolf?1:0,dt/library[Professions[pose.job]].Find("Transform").length);
                    if(pose.action!=null && time-pose.actionAt>=pose.action.length) pose.action=null;
                    netPoses[p]=pose;
                    p.role=library[pose.wolf && pose.morph>=1 ? MonsterDrawingName : Professions[pose.job]]; p.winter=library[p.role.name+"Winter"];
                }
                if(netPoses.TryGetValue(localResident,out var local)) BindNetPose(localResident,local);
                if(watchHunter!=null) StepWatchHunter(time,dt);
                foreach(var p in residents) if(!NetIsHuman(p) && p!=watchHunter && !ResidentFallen(p)) WalkVillageErrand(p,time,dt);
                UpdateAltars(time);
                NetUpdateAnimals(time,dt);
                UpdateNightSky(dt,time,false);
            }
            ConsiderPatrolNight(time);
            UpdateMarketDay();
            NetStepMovement(time,dt,false);
            if(!CouncilActive && !WatchFinished)
            {
                foreach(var p in residents)
                {
                    bool warming=MoonIsUp && !NetResidentMoving(p) && HeatAt(p.at)!=null;
                    p.waitAtFire=warming?p.waitAtFire+dt:0;
                    if(!CanHold(p)) Owner(p).bag.Stow();
                }
                StepPatrols(time,dt);
                UpdateItemEffects(time); CheckWatchVictory();
            }
            if(WatchFinished && net.RoundStarted) net.SetRoundStarted(false);
        }
        private float nextLobbyStart;

        private void NetClientFrame(float time,float dt)
        {
            var keys=vigilControl ? null : Keyboard.current;
            if (!vigilControl) UpdateFlatHudInput();
            if (net.LocalPeer==net.OwnerPeer && !WatchRunning && !net.RoundStarted)
            {
                net.RefreshRoom();
                if (net.RoomInfo?.waitForFull==true && net.CanStartLobby && Time.unscaledTime>=nextLobbyStart)
                {
                    nextLobbyStart=Time.unscaledTime+2;
                    NetSendCommand(NetStart);
                }
            }
            if(keys?.f3Key.wasPressedThisFrame==true && net.CanStartLobby && !HudConsumesInput && !CouncilActive && !CraftOpen) NetSendCommand(NetStart);
            NetCraftFrame(time,dt,!vigilControl && !OnlineMenuOpen && !CouncilActive && !HudConsumesInput && !WatchFinished && ResidentCanAct(localResident));
            if (vigilControl) PumpVigilControl();
            bool canInput=!OnlineMenuOpen && !CouncilActive && !HudConsumesInput && !CraftConsumesInput && !CraftOpen && !WatchFinished;
            if(canInput && keys!=null && ResidentCanAct(localResident))
            {
                if(keys.tabKey.wasPressedThisFrame) NetSendCommand(NetTrade);
                if(keys.zKey.wasPressedThisFrame) NetSendCommand(NetPickup);
                HandleVillageJobInput(keys);
                HandleMonsterInput(keys);
                if(!VampireForm && keys.vKey.wasPressedThisFrame) RefreshFocus(true);
                if(!VampireForm && keys.xKey.wasPressedThisFrame) NetSendCommand(NetUse,w=>w.Write((ushort)NetResidentId(Owner(localResident).focus)));
                if(keys.bKey.wasPressedThisFrame && ActiveSlot>=0) DropItemSlot(ActiveSlot,false);
                if(keys.rKey.wasPressedThisFrame) NetSendCommand(NetRescue);
                if(keys.spaceKey.wasPressedThisFrame) NetSendCommand(NetInteract);
                if(keys.tKey.wasPressedThisFrame) NetSendCommand(NetTransform);
                if(keys.fKey.wasPressedThisFrame) NetSendCommand(NetTorch);
            }
            if(WatchSpectating && keys?.f2Key.wasPressedThisFrame==true && !CouncilTyping) CycleCouncilObserver();
            UpdateView(dt,HudConsumesInput || CouncilTyping || CraftOpen ? null : keys);
            NetStepMovement(time,dt,canInput);
            if(!CouncilActive) flatView.Zoom(villageCamera,canInput?(Mouse.current?.scroll.ReadValue().y??0):0,dt);
            flatView.Pose(viewCos,viewSin,upright); UpdateCamera(dt);
            UpdateDaylight(0,time,false,false); UpdateNightSky(dt,time,false);
            AnimateScenery(time); UpdateAltars(time); NetDrawAnimals(time,dt); UpdateWildLights(time);
            UpdateMarketWorld(time,dt);
            if(!CouncilActive)
            {
                UpdateResidents(time,dt);
                foreach(var resident in residents)
                {
                    var a=Owner(resident);
                    if(a.lost || IsIncapacitated(resident))
                    {
                        var clip=resident.role.Find("Wounded")??resident.role.Find("IdleSouth");
                        SetDrawing(resident.figure,clip.At(a.lost?clip.length-.001f:time-a.hurtAt)); resident.breath.enabled=false;
                    }
                    else if(NetMorphing(resident))
                    {
                        var pose=netPoses[resident];
                        DrawMonsterMorph(resident,library[Professions[pose.job]],pose.morph,time);
                    }
                    else if(netPoses.TryGetValue(resident,out var pose) && pose.action!=null && time-pose.actionAt<pose.action.length)
                    {
                        var clip=pose.wolf && pose.action.name.StartsWith("Lunge",StringComparison.Ordinal)
                            ? resident.role.Find("Lunge"+resident.facing) ?? pose.action : pose.action;
                        SetDrawing(resident.figure,clip.At(time-pose.actionAt));
                    }
                    DrawItemInHand(resident);
                    DrawBatTravel(resident,time);
                }
                RefreshFocus(false); DrawFocus(time); NetPoseItems(time);
            }
            else PoseSuspendedVillage();
            StepPatrolPresentation(time,dt);
            DrawNightWatch(time);
            DrawBelfry(time); UpdateCouncilWorld(time); TrackTravellerInk(); FindStones();
        }
    }
}
