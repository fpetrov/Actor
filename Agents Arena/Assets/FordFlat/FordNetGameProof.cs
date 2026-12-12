using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Only a deliberately launched staging worker can arrange these fixtures. Clients
        // perform the same commands, and consume the same filtered state, as ordinary people.
        private enum ProofStage : byte
        {
            Waiting, StartWatch, PrivateRole, SelectPocket, MovePocket, DropOne, ShareItem, LightTorch, EatBread, ShootBolt,
            CastTrackingSalt, LayTrap, TriggerTrap, CollectOne, CollectTwo, CollectThree, ResumePrivateSeat, DayTransformDenied,
            NightTransform, HiddenWolf, Wound, Rescue, NightBellDenied, EarlyBellDenied, Ring, Speak,
            SealBallot, Verdict, DawnMemorial, SecondBell, ExileWolf, VillageVictory, Done, Failed
        }
        [Serializable]
        private sealed class GameProofReceipt
        {
            public bool passed;
            public string status;
            public int peer, steps;
            public string[] observed;
        }
        private sealed class GameProofState
        {
            internal string path;
            internal bool authority,quit,done,sent,recorded;
            internal ProofStage stage;
            internal double began,changed,nextWire;
            internal int actor,subject,index,other,commandBase,victim,resumeResident;
            internal bool dropRequested,disconnected,resumed;
            internal string error;
            internal readonly HashSet<int> ready=new(), acknowledged=new();
            internal readonly List<string> observed=new();
        }
        private const byte ProofWire=242;
        private bool qaOptionsRead;
        private GameProofState qa;

        private static string ProofOption(string[] args,string key)
        {
            int i=Array.IndexOf(args,key); return i>=0 && i+1<args.Length ? args[i+1] : null;
        }
        private void AttachGameProof(FordNetSession s)
        {
            if(!qaOptionsRead)
            {
                qaOptionsRead=true;
                var args=Environment.GetCommandLineArgs();
                string file=ProofOption(args,s.IsAuthority?"--ford-game-server-proof":"--ford-game-proof");
                bool permitted=s.IsAuthority ? ProofOption(args,"--ford-scenario")=="village" : !string.IsNullOrEmpty(file);
                if(permitted) qa=new GameProofState{path=file,authority=s.IsAuthority,
                    quit=!s.IsAuthority && Array.IndexOf(args,"--ford-proof-quit")>=0,began=Time.realtimeSinceStartupAsDouble};
            }
            if(qa==null) return;
            if(qa.authority)
            {
                s.Command+=GameProofReply;
                s.PeerLeft+=GameProofDisconnected;
                s.PeerJoined+=GameProofResumed;
            }
            else s.State+=GameProofNotice;
        }
        private void DetachGameProof(FordNetSession s)
        {
            if(qa==null) return;
            s.Command-=GameProofReply; s.State-=GameProofNotice;
            s.PeerLeft-=GameProofDisconnected; s.PeerJoined-=GameProofResumed;
        }
        private void GameProofDisconnected(int peer)
        {
            if(qa.stage==ProofStage.ResumePrivateSeat && peer==qa.actor) qa.disconnected=true;
        }
        private void GameProofResumed(int peer,string name)
        {
            if(qa.stage==ProofStage.ResumePrivateSeat && qa.disconnected && peer==qa.actor) qa.resumed=true;
        }
        private void GameProofReply(int peer,byte[] buf,int len)
        {
            if(len!=10 || buf[0]!=ProofWire || FordMotion.GetInt(buf,1)!=-1 || buf[9]!=43) return;
            if(buf[5]==0) qa.ready.Add(peer);
            else if(buf[5]==(byte)qa.stage) qa.acknowledged.Add(peer);
        }
        private void GameProofNotice(byte[] buf,int len)
        {
            if(len<12 || buf[0]!=ProofWire || buf[1]!=1) return;
            var incoming=(ProofStage)buf[2];
            if(incoming<=qa.stage || (int)incoming>(int)ProofStage.Failed) return;
            qa.actor=buf[3]; qa.subject=buf[4]; qa.index=FordMotion.GetInt(buf,5); qa.other=buf[9];
            int message=buf[10]; if(11+message>len) return;
            qa.error=message==0 ? null : System.Text.Encoding.UTF8.GetString(buf,11,message);
            qa.stage=incoming; qa.sent=qa.recorded=false; qa.changed=Time.realtimeSinceStartupAsDouble; qa.nextWire=0;
        }
        private void SendGameProofReply(ProofStage stage)
        {
            byte[] reply={ProofWire,255,255,255,255,(byte)stage,0,0,0,43};
            net.SendCommand(reply,true,reply.Length);
        }
        private void BroadcastGameStage()
        {
            var message=System.Text.Encoding.UTF8.GetBytes(qa.error??"");
            var data=new byte[12+Math.Min(160,message.Length)];
            data[0]=ProofWire; data[1]=1; data[2]=(byte)qa.stage; data[3]=(byte)qa.actor; data[4]=(byte)qa.subject;
            FordMotion.PutInt(data,5,qa.index); data[9]=(byte)qa.other; data[10]=(byte)(data.Length-12);
            Array.Copy(message,0,data,11,data[10]);
            foreach(int peer in net.Peers) net.SendState(peer,data,true,data.Length);
        }
        private void RunGameProof()
        {
            if(qa==null || qa.done) return;
            double now=Time.realtimeSinceStartupAsDouble;
            if(qa.authority)
            {
                if(qa.stage==ProofStage.Waiting)
                {
                    if(qa.ready.Count>=2 && net.Peers.Length==2 && netSeats.Count==2)
                        BeginGameStage(ProofStage.StartWatch,now);
                    return;
                }
                if(now>=qa.nextWire) { BroadcastGameStage(); qa.nextWire=now+.35; }
                if(qa.stage==ProofStage.Done || qa.stage==ProofStage.Failed)
                {
                    // Repeat the final receipt so reconnecting clients can collect it.
                    if(now>qa.changed+2) CompleteGameProof(qa.stage==ProofStage.Done);
                    return;
                }
                if(qa.stage==ProofStage.DawnMemorial && !CouncilActive && watchDay<2) timeOfDay=.24999f;
                if((qa.stage==ProofStage.SealBallot || qa.stage==ProofStage.ExileWolf) && councilPhase==CouncilPhase.Voting)
                    councilTime=Mathf.Min(1,councilTime);
                if(qa.stage==ProofStage.ResumePrivateSeat && !qa.dropRequested && now-qa.changed>.65)
                {
                    qa.dropRequested=true;
                    net.DropProofConnection(qa.actor);
                }
                if(qa.acknowledged.Count==2 && net.Peers.Length==2 && GameStageVerified(true))
                {
                    qa.observed.Add(qa.stage.ToString());
                    BeginGameStage((ProofStage)((int)qa.stage+1),now);
                }
                else if(now-qa.changed>22)
                {
                    qa.error="Stage "+qa.stage+" timed out; observer receipts "+string.Join(",",qa.acknowledged);
                    BeginGameStage(ProofStage.Failed,now);
                }
            }
            else
            {
                if(qa.stage==ProofStage.Failed || qa.stage==ProofStage.Done) { CompleteGameProof(qa.stage==ProofStage.Done); return; }
                if(qa.stage==ProofStage.Waiting)
                {
                    if(now>=qa.nextWire) { SendGameProofReply(ProofStage.Waiting); qa.nextWire=now+.6; }
                    if(now-qa.began>100) { qa.error="No dedicated scenario worker and second tester"; CompleteGameProof(false); }
                    return;
                }
                bool canSend=qa.stage!=ProofStage.Speak || councilPhase==CouncilPhase.Discussion;
                canSend &= qa.stage!=ProofStage.SealBallot && qa.stage!=ProofStage.ExileWolf || councilPhase==CouncilPhase.Voting;
                if(!qa.sent && canSend && now-qa.changed>.23 && netReceived)
                {
                    IssueGameProofCommand();
                    qa.sent=true;
                }
                if(qa.sent && now>=qa.nextWire && now-qa.changed>.38 && GameStageVerified(false))
                {
                    if(!qa.recorded) { qa.observed.Add(qa.stage.ToString()); qa.recorded=true; }
                    SendGameProofReply(qa.stage); qa.nextWire=now+.5;
                }
                if(now-qa.changed>35) { qa.error="No authoritative transition after "+qa.stage; CompleteGameProof(false); }
            }
        }
        private void ProofPlace(Resident p,Vector2 point)
        {
            p.at=point;
            var owner=Owner(p);
            owner.home=owner.destination=owner.lastStep=point; owner.nextErrand=Time.timeSinceLevelLoad+100;
            if(p==localResident) feet=previousFeet=point;
        }
        private void BeginGameStage(ProofStage next,double now)
        {
            qa.stage=next; qa.acknowledged.Clear(); qa.changed=now; qa.nextWire=0;
            if(next==ProofStage.Done || next==ProofStage.Failed) { BroadcastGameStage(); return; }
            int ownerPeer=net.OwnerPeer;
            int guestPeer=net.Peers[0]==ownerPeer ? net.Peers[1] : net.Peers[0];
            var owner=netSeats[ownerPeer]; var guest=netSeats[guestPeer];
            int wolfPeer=NetPeerOf(rivalTraveller);
            int villager=wolfPeer==ownerPeer ? guestPeer : ownerPeer;
            if(qa.victim==0) qa.victim=NetResidentId(residents.Find(p=>!NetIsHuman(p) && !ResidentFallen(p)));
            var npc=NetResident(qa.victim);
            qa.actor=ownerPeer; qa.other=guestPeer; qa.subject=NetResidentId(npc); qa.index=0;
            switch(next)
            {
                case ProofStage.PrivateRole:
                    qa.actor=wolfPeer; break;
                case ProofStage.SelectPocket:
                    ProofPlace(owner,flatView.StartAt); ProofPlace(guest,DropSpot(owner.at,Vector2.up,3));
                    // Only arrange starting material. The paired clients move and exchange it.
                    Owner(owner).bag.RestorePocket(4,FordItem.Flour,2); Owner(owner).bag.Stow();
                    break;
                case ProofStage.ShareItem:
                    qa.actor=guestPeer;
                    var loose=looseItems.Find(x=>x.kind==FordItem.Flour && Vector2.Distance(x.at,owner.at)<26);
                    if(loose!=null) ProofPlace(guest,loose.at);
                    break;
                case ProofStage.LightTorch:
                    Owner(owner).bag.RestorePocket(0,FordItem.Oil,1);
                    qa.index=0; var torch=torches[0]; SetTorchLit(torch,false);
                    ProofPlace(owner,DropSpot(torch.position,Vector2.up,12));
                    ProofPlace(guest,DropSpot(torch.position,Vector2.right,48));
                    break;
                case ProofStage.EatBread:
                    ProofPlace(owner,flatView.StartAt);
                    Owner(owner).bag.RestorePocket(4,FordItem.Bread,1); Owner(owner).bag.RestoreSelection(4);
                    break;
                case ProofStage.ShootBolt:
                    ProofPlace(owner,flatView.StartAt); ProofPlace(npc,DropSpot(owner.at,Vector2.right,42));
                    ProofPlace(guest,DropSpot(owner.at,Vector2.left,35));
                    Owner(owner).bag.RestorePocket(4,FordItem.Crossbow,1); Owner(owner).bag.RestorePocket(3,FordItem.Bolt,1);
                    Owner(owner).bag.RestoreSelection(4);
                    break;
                case ProofStage.CastTrackingSalt:
                case ProofStage.LayTrap:
                    ProofPlace(owner,flatView.StartAt); ProofPlace(guest,DropSpot(owner.at,Vector2.right,23));
                    Owner(owner).bag.RestorePocket(4,next==ProofStage.LayTrap ? FordItem.Snare : FordItem.WispSalt,1);
                    Owner(owner).bag.RestoreSelection(4);
                    qa.subject=NetResidentId(guest); break;
                case ProofStage.TriggerTrap:
                    qa.subject=NetResidentId(guest);
                    if(watchSnares.Count>0) ProofPlace(guest,watchSnares[watchSnares.Count-1].at);
                    break;
                case ProofStage.CollectOne: case ProofStage.CollectTwo: case ProofStage.CollectThree:
                    qa.actor=wolfPeer;
                    // The preceding trap belongs to a separate scenario. Let its victim
                    // act here regardless of how quickly the two clients acknowledged it.
                    Owner(guest).snareEnd=0;
                    qa.index=stones.FindIndex(s=>s.phase==StonePhase.Charged);
                    if(qa.index>=0)
                    {
                        var altar=wildMap.sites[qa.index].Point;
                        ProofPlace(netSeats[wolfPeer],DropSpot(altar,Vector2.up,14));
                        var observer=altar;
                        if(next==ProofStage.CollectTwo)
                            foreach(var site in wildMap.sites)
                                if((site.Point-altar).sqrMagnitude>(observer-altar).sqrMagnitude) observer=site.Point;
                        ProofPlace(netSeats[villager],DropSpot(observer,Vector2.right,32));
                    }
                    timeOfDay=.48f; break;
                case ProofStage.ResumePrivateSeat:
                    qa.actor=wolfPeer; qa.resumeResident=NetPeerResident(wolfPeer); break;
                case ProofStage.DayTransformDenied: case ProofStage.NightTransform:
                    qa.actor=wolfPeer;
                    timeOfDay=next==ProofStage.NightTransform ? .83f : .48f;
                    if(next==ProofStage.NightTransform)
                    {
                        nightWeather=NightWeather.Thunderstorm; nightSelected=true;
                        ProofPlace(netSeats[villager],DropSpot(netSeats[wolfPeer].at,Vector2.right,48));
                    }
                    break;
                case ProofStage.HiddenWolf:
                    qa.actor=wolfPeer;
                    var far=netSeats[wolfPeer].at;
                    foreach(var site in wildMap.sites)
                        if((site.Point-netSeats[wolfPeer].at).sqrMagnitude>(far-netSeats[wolfPeer].at).sqrMagnitude)
                            far=site.Point;
                    ProofPlace(netSeats[villager],DropSpot(far,Vector2.up,18));
                    break;
                case ProofStage.Wound:
                    qa.actor=wolfPeer;
                    ProofPlace(netSeats[villager],DropSpot(flatView.StartAt,Vector2.left,52));
                    ProofPlace(netSeats[wolfPeer],flatView.StartAt); ProofPlace(npc,DropSpot(flatView.StartAt,Vector2.right,5));
                    break;
                case ProofStage.Rescue:
                    Owner(netSeats[villager]).bag.RestorePocket(0,FordItem.Bandage,1);
                    qa.actor=villager; ProofPlace(netSeats[villager],npc.at); break;
                case ProofStage.NightBellDenied: case ProofStage.EarlyBellDenied: case ProofStage.Ring:
                    qa.actor=villager;
                    ProofPlace(netSeats[villager],CouncilBellDoor);
                    timeOfDay=next==ProofStage.NightBellDenied ? .84f : next==ProofStage.EarlyBellDenied ? .34f : .66f;
                    break;
                case ProofStage.Speak:
                    qa.actor=villager;break;
                case ProofStage.SealBallot:
                    qa.actor=villager; councilTime=TalkSeconds;
                    break;
                case ProofStage.Verdict:
                    var target=SeatFor(npc);
                    if(target!=null)
                    {
                        foreach(var s in CouncilSeats) if(!s.isTraveller) s.ballot=s==target ? Abstain : target.number-1;
                        councilTime=VoteSeconds;
                    }
                    break;
                case ProofStage.DawnMemorial:
                    councilTime=VerdictSeconds; break;
                case ProofStage.SecondBell:
                    qa.actor=villager; ProofPlace(netSeats[villager],CouncilBellDoor);
                    timeOfDay=.66f; councilReadyAt=Time.timeSinceLevelLoad;
                    break;
                case ProofStage.ExileWolf:
                    qa.actor=villager; qa.subject=NetResidentId(rivalTraveller);
                    if(councilPhase==CouncilPhase.Ringing) StepCouncil(RingSeconds+.1f);
                    if(councilPhase==CouncilPhase.Discussion) StepCouncil(TalkSeconds+.1f);
                    break;
                case ProofStage.VillageVictory:
                    qa.actor=villager; qa.subject=NetResidentId(rivalTraveller);
                    foreach(var seat in CouncilSeats) if(!seat.isTraveller) seat.ballot=SeatFor(rivalTraveller).number-1;
                    councilTime=VoteSeconds; break;
            }
            netLastCommand.TryGetValue(qa.actor,out qa.commandBase);
            netNextState=0;
            Debug.Log("[Ford scenario] "+next+" subject="+qa.subject+" actor="+qa.actor+" fixture="+qa.index);
        }

        private void IssueGameProofCommand()
        {
            bool actor=qa.actor==net.LocalPeer;
            switch(qa.stage)
            {
                case ProofStage.StartWatch: if(actor) NetSendCommand(NetStart);break;
                case ProofStage.SelectPocket: if(actor) SelectItemSlot(4);break;
                case ProofStage.MovePocket: if(actor) MoveItemSlot(4,3);break;
                case ProofStage.DropOne: if(actor) DropItemSlot(3,false);break;
                case ProofStage.ShareItem: if(actor) NetSendCommand(NetPickup);break;
                case ProofStage.LightTorch: if(actor) NetSendCommand(NetTorch);break;
                case ProofStage.EatBread: case ProofStage.ShootBolt: case ProofStage.CastTrackingSalt: case ProofStage.LayTrap:
                    if(actor) NetSendCommand(NetUse,w=>w.Write((ushort)qa.subject));break;
                case ProofStage.CollectOne: case ProofStage.CollectTwo: case ProofStage.CollectThree: case ProofStage.Wound:
                    if(actor) NetSendCommand(NetInteract);break;
                case ProofStage.DayTransformDenied: case ProofStage.NightTransform:
                    if(actor) NetSendCommand(NetTransform);break;
                case ProofStage.Rescue: if(actor) NetSendCommand(NetRescue);break;
                case ProofStage.NightBellDenied: case ProofStage.EarlyBellDenied: case ProofStage.Ring: case ProofStage.SecondBell:
                    if(actor) NetSendCommand(NetRing);break;
                case ProofStage.Speak:
                    // The bell finishes acoustically before chat opens. Retry only if the
                    // fixture is still ringing and no chat command has yet been submitted.
                    if(councilPhase==CouncilPhase.Discussion) NetSendCommand(NetSpeak,w=>w.Write("У брода "+net.LocalPeer));break;
                case ProofStage.SealBallot: case ProofStage.ExileWolf:
                    if(councilPhase==CouncilPhase.Voting && SeatFor(NetResident(qa.subject)) is CouncilSeat target)
                        NetSendCommand(NetVote,w=>w.Write((sbyte)(actor ? target.number-1 : Abstain)));
                    break;
            }
        }

        private bool GameStageVerified(bool server)
        {
            bool actor=server || net.LocalPeer==qa.actor;
            var person=NetResident(NetPeerResident(qa.actor));
            var subject=NetResident(qa.subject);
            var bag=person!=null ? Owner(person).bag : null;
            bool commandIn=server && netLastCommand.TryGetValue(qa.actor,out int seq) && seq>qa.commandBase;
            switch(qa.stage)
            {
                case ProofStage.StartWatch: return WatchRunning;
                case ProofStage.PrivateRole:
                    return server ? rivalTraveller!=null && netPoses[rivalTraveller].marked :
                        carriesWolfMark==actor && netPoses[localResident].marked==actor &&
                        !residents.Exists(p=>p!=localResident && netPoses.TryGetValue(p,out var pose) && pose.marked);
                case ProofStage.SelectPocket: return bag?.Equipped==FordItem.Flour && (!actor || bag.Active==4 && bag.Count(4)==2);
                case ProofStage.MovePocket: return bag?.Equipped==FordItem.Flour && (!actor || bag.Active==3 && bag.Count(3)==2 && bag.Count(4)==0);
                case ProofStage.DropOne:
                    return looseItems.Exists(x=>x.kind==FordItem.Flour && Vector2.Distance(x.at,person.at)<30) &&
                        (!actor || bag.Count(3)==1);
                case ProofStage.ShareItem:
                    return (!actor || bag.Total(FordItem.Flour)==1) && !looseItems.Exists(x=>x.kind==FordItem.Flour && Vector2.Distance(x.at,person.at)<24);
                case ProofStage.LightTorch: return torches.Count>qa.index && torches[qa.index].lit && (!actor || bag.Total(FordItem.Oil)==0);
                case ProofStage.EatBread:
                    return !actor || Owner(person).fedEnd>Time.timeSinceLevelLoad && NetActorSpeed(person)>78 && bag.Item(4)==FordItem.None;
                case ProofStage.ShootBolt:
                    return Owner(subject).restraint==FordItem.Crossbow && IsSnaredResident(subject) && (!actor || bag.Total(FordItem.Bolt)==0);
                case ProofStage.CastTrackingSalt:
                    return subject!=null && (!server && localResident!=subject || Owner(subject).markEnd>Time.timeSinceLevelLoad+.2f);
                case ProofStage.LayTrap: return watchSnares.Count>0;
                case ProofStage.TriggerTrap: return IsSnaredResident(subject);
                case ProofStage.CollectOne: case ProofStage.CollectTwo: case ProofStage.CollectThree:
                    int wanted=(int)qa.stage-(int)ProofStage.CollectOne+1;
                    var expectedStone=!actor && qa.stage==ProofStage.CollectTwo ? StonePhase.Dormant : StonePhase.Spent;
                    return qa.index>=0 && stones[qa.index].phase==expectedStone &&
                        (server ? netPoses[person].runes==wanted : runeCount==(actor?wanted:0));
                case ProofStage.ResumePrivateSeat:
                    return server ? qa.resumed && qa.resumeResident==NetPeerResident(qa.actor) && netPoses[person].runes==3 :
                        runeCount==(actor?3:0) && carriesWolfMark==actor && net.IsClientReady && net.Peers.Length==2;
                case ProofStage.DayTransformDenied:
                    return !NetActorWolf(person) && (!server || commandIn) && (!actor || (server?netPoses[person].runes:runeCount)==3);
                case ProofStage.NightTransform:
                    return NetActorWolf(person) && !NetMorphing(person) && nightWeather==NightWeather.Thunderstorm;
                case ProofStage.HiddenWolf:
                    if(server) return !NetObservable(netSeats[qa.actor==net.OwnerPeer?qa.other:net.OwnerPeer],person);
                    return actor ? wolfForm : !NetActorWolf(person) && networkGaits[NetResidentId(person)]==null;
                case ProofStage.Wound: return IsWoundedResident(subject);
                case ProofStage.Rescue: return !IsWoundedResident(subject) && (!actor || bag.Total(FordItem.Bandage)==0);
                case ProofStage.NightBellDenied: case ProofStage.EarlyBellDenied: return !CouncilActive && (!server || commandIn);
                case ProofStage.Ring: case ProofStage.SecondBell: return CouncilActive;
                case ProofStage.Speak:
                    return councilPhase==CouncilPhase.Discussion && SeatFor(person)?.spoken=="У брода "+qa.actor &&
                        netSeats.Count==2 && CouncilSeats.FindAll(s=>s.isTraveller && s.spoken=="У брода "+NetPeerOf(s.person)).Count==2;
                case ProofStage.SealBallot: case ProofStage.ExileWolf:
                    var local=server ? SeatFor(person) : CouncilLocalSeat;
                    var target=SeatFor(subject);
                    if(councilPhase!=CouncilPhase.Voting || target==null || local==null || local.ballot!=(actor ? target.number-1 : Abstain)) return false;
                    foreach(var seat in CouncilSeats)
                        if(seat.isTraveller && seat!=local && (server ? seat.ballot!=Abstain : seat.ballot!=0)) return false;
                    return true;
                case ProofStage.Verdict:
                    return councilPhase==CouncilPhase.Verdict && CouncilCondemned?.person==subject &&
                        councilBays.Exists(b=>b.exile==subject);
                case ProofStage.VillageVictory:
                    return vigil==Vigil.VillageWins && councilBays.Count==2 && councilBays[0].bones && councilBays[1].exile==subject;
                case ProofStage.DawnMemorial:
                    return !CouncilActive && councilBays.Exists(b=>b.exile==subject && b.bones);
            }
            return false;
        }

        private void CompleteGameProof(bool success)
        {
            qa.done=true;
            var r=new GameProofReceipt{passed=success,peer=qa.authority?0:net.LocalPeer,steps=qa.observed.Count,
                status=success?"Two clients and the dedicated authority observed every scenario":qa.error??"Scenario failed",
                observed=qa.observed.ToArray()};
            if(!string.IsNullOrEmpty(qa.path))
            {
                var path=Path.GetFullPath(qa.path); Directory.CreateDirectory(Path.GetDirectoryName(path));
                File.WriteAllText(path,JsonUtility.ToJson(r,true));
            }
            Debug.Log("[Ford scenario] "+r.status);
            if(qa.quit) Application.Quit(success?0:1);
        }
    }
}
