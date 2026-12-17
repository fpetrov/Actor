using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private static void NetPoint(BinaryWriter w,Vector2 v) { w.Write(v.x); w.Write(v.y); }
        private static Vector2 NetPoint(BinaryReader r) => new(r.ReadSingle(),r.ReadSingle());
        private static float NetLeft(float end,float now) => Mathf.Max(0,end-now);
        private bool netHasWeather;
        private float netStrikeEpoch=-1;
        private void NetSendState(int peer)
        {
            var w=netWriter; netBuffer.SetLength(0);
            float t=Time.timeSinceLevelLoad;
            w.Write((byte)3); w.Write(netSerial); w.Write(netRound);
            w.Write(timeOfDay); w.Write((byte)vigil); w.Write(watchDay); w.Write((byte)watchJobs); w.Write(watchResult??"");
            w.Write((byte)nightWeather); w.Write(strikeAt); w.Write(t-strikeAt); w.Write(strikeSeed); NetPoint(w,strikeGround);
            if(!netNotices.TryGetValue(peer,out var notice) || notice.until<=t) netNotices.TryGetValue(0,out notice);
            w.Write(notice.until>t ? notice.text : ""); w.Write(NetLeft(notice.until,t));
            var recipient=netSeats[peer];
            var viewpoint=NetViewpoint(recipient);
            w.Write((byte)residents.Count);
            foreach(var p in residents)
            {
                bool me=p==recipient, visible=NetObservable(recipient,p);
                var a=Owner(p);
                netPoses.TryGetValue(p,out var pose);
                bool wolf=pose.wolf;
                float transformation=pose.morph, actionAt=pose.actionAt;
                var actionClip=pose.action;
                if(p==watchHunter)
                {
                    wolf=hunterIsWolf;
                    float progress=Mathf.Clamp01((t-hunterTransform)/hunterCivilian.Find("Transform").length);
                    transformation=wolf ? progress : 1-progress;
                    actionAt=hunterLastLunge;
                    actionClip=wolf && t-actionAt<.55f ? library[MonsterDrawingName].Find("Lunge"+p.facing) : null;
                }
                w.Write((byte)NetPeerOf(p)); w.Write((byte)NetActorTrade(p)); NetPoint(w,visible?p.at:Vector2.zero);
                w.Write((byte)(visible && wolf ? 1 : 0));
                w.Write((byte)Mathf.Clamp(Mathf.RoundToInt((visible?transformation:0)*255),0,255));
                w.Write((byte)((a.wounded && visible?1:0)|(a.lost && visible?2:0)|(councilExiles.Contains(p)?4:0)|(visible?8:0)|(vampireNight && (me && p==rivalTraveller || visible && wolf)?16:0)|(visible && a.patrolBleeding?32:0)));
                w.Write(visible?NetLeft(a.snareEnd,t):0); w.Write(visible?a.snareLength:0); w.Write((byte)(visible?a.restraint:FordItem.None)); w.Write(visible?t-a.hurtAt:0);
                w.Write((byte)(visible?a.bag.Equipped:FordItem.None));
                w.Write(visible && actionClip!=null && t-actionAt<actionClip.length ? actionClip.name : "");
                w.Write(visible && actionClip!=null ? t-actionAt : 0);
                NetWriteMonsterBody(w,p,visible,me,t);
                if(!me) continue;
                w.Write(p==rivalTraveller); w.Write((byte)pose.runes); w.Write((sbyte)a.bag.Active);
                for(int slot=0;slot<FordSatchel.Size;slot++) { w.Write((byte)a.bag.Item(slot)); w.Write((byte)a.bag.Count(slot)); }
                w.Write(NetLeft(a.fedEnd,t)); w.Write(NetLeft(a.markEnd,t)); w.Write(a.markLength); w.Write((byte)a.markKind);
                w.Write(NetLeft(a.lungeReady,t)); w.Write(NetLeft(a.shotReady,t));
            }
            w.Write((ushort)torches.Count); foreach(var torch in torches) w.Write(torch.lit && NetInRange(viewpoint,torch.position));
            w.Write((ushort)stones.Count);
            for(int i=0;i<stones.Count;i++)
            {
                if(recipient!=rivalTraveller && !NetInRange(viewpoint,wildMap.sites[i].Point))
                { w.Write((byte)StonePhase.Dormant); continue; }
                var stone=stones[i];
                w.Write((byte)((int)stone.phase|(stone.debris?8:0))); if(stone.phase!=StonePhase.Dormant) w.Write(t-stone.since);
            }
            NetWriteGround(w,t,viewpoint,recipient);
            NetWriteCouncil(w,recipient,t);
            NetWriteFauna(w,viewpoint);
            NetWriteCraftState(peer,w);
            byte clue=FindCraftBellClue(recipient.at,out var point);
            w.Write(clue); if(clue!=0) NetPoint(w,point);
            NetWriteVillageExtensions(w,recipient,t);
            NetWritePatrols(w,t,viewpoint);
            NetWriteSpeech(w,recipient,t);
            // Room protocol 4 already sends elapsed phase time. Keep that
            // layout intact and append the discussion length for new guests.
            if(councilPhase==CouncilPhase.Discussion)
            {
                w.Write((byte)TalkSeconds);
                w.Write((byte)CouncilReadyCount);
                w.Write((byte)CouncilVoterCount);
                w.Write(SeatFor(recipient)?.readyToVote == true);
                w.Write(councilDiscussionRevision);
            }
            net.SendState(peer,netBuffer.GetBuffer(),true,(int)netBuffer.Length);
        }

        private void NetReceiveState(byte[] data,int length)
        {
            if(NetAuthority || net==null || length<=0) return;
            using var stream=new MemoryStream(data,0,length,false);
            using var r=new BinaryReader(stream);
            byte wire=r.ReadByte();
            if(wire!=1 && wire!=2 && wire!=3) return;
            int seq=r.ReadInt32(); if(seq<=netSnapshotSequence) return;
            netSnapshotSequence=seq;
            int epoch=r.ReadInt32();
            bool initial=!netReceived || epoch!=netRound;
            if(initial)
            {
                NetStopMovement(); FinishCouncilClearing(); NetClearMemorials(); ResetCouncil(); CloseCouncilDraft(); NetResetCraft();
                netRound=epoch; netHasWeather=false; netStrikeEpoch=-1; vampireNight=false; batDestination=-1;
            }
            float t=Time.timeSinceLevelLoad;
            timeOfDay=r.ReadSingle(); vigil=(Vigil)r.ReadByte(); watchDay=r.ReadInt32(); watchJobs=r.ReadByte(); watchResult=r.ReadString();
            nightWeather=(NightWeather)r.ReadByte(); nightSelected=timeOfDay>=.72f || timeOfDay<.28f; netHasWeather=true;
            float strike=r.ReadSingle(),age=r.ReadSingle(); strikeSeed=r.ReadSingle(); strikeGround=NetPoint(r);
            if(strike!=netStrikeEpoch)
            {
                strikeAt=t-age; netStrikeEpoch=strike;
                if(age<.9f && age>=0 && thunder && thunderClip) thunder.PlayDelayed(.17f+Vector2.Distance(feet,strikeGround)*.006f);
            }
            runeMessage=r.ReadString(); messageUntil=t+r.ReadSingle();
            int count=r.ReadByte();
            if(initial) NetResetClientRoster(count);
            bool fromPatrolBriefing = councilPhase == CouncilPhase.PatrolBriefing;
            Vector2 arrival = feet;
            NetEnsureResident(count); netSeats.Clear();
            for(int id=1;id<=count;id++)
            {
                var p=NetResident(id); int peer=r.ReadByte(), job=r.ReadByte(); Vector2 position=NetPoint(r);
                bool me=peer==NetLocalPeer && peer!=0;
                if(peer!=0) netSeats[peer]=p;

                netPoses.TryGetValue(p,out var pose); pose.job=job; pose.wolf=r.ReadByte()!=0; pose.morph=r.ReadByte()/255f;
                byte condition=r.ReadByte(); bool visible=(condition&8)!=0;
                bool stayedVisible=visible && netInSight.Contains(p);
                if(visible) { if(netInSight.Add(p) || initial) p.at=position; } else netInSight.Remove(p);
                var a=Owner(p);
                if (!initial && (me || stayedVisible))
                {
                    if ((condition&2)!=0 && !a.lost) PlayCombat(CombatCue.Death,position);
                    else if ((condition&1)!=0 && !a.wounded) PlayCombat(CombatCue.Wound,position);
                }
                 a.wounded=(condition&1)!=0; a.patrolBleeding=(condition&32)!=0; a.lost=(condition&2)!=0;
                if((condition&4)!=0) councilExiles.Add(p); else councilExiles.Remove(p);
                a.snareEnd=t+r.ReadSingle(); a.snareLength=r.ReadSingle(); a.restraint=(FordItem)r.ReadByte(); a.hurtAt=t-r.ReadSingle();
                FordItem equipped=(FordItem)r.ReadByte(); string actionName=r.ReadString(); pose.actionAt=t-r.ReadSingle();
                bool vampire=(condition&16)!=0;
                if(wire>=2) NetReadMonsterBody(r,p,me,t,position);
                if (vampire) vampireNight=true;
                var body=library[pose.wolf && pose.morph>=1 ? vampire ? "Vampire" : "Werewolf" : Professions[job]];
                p.role=body; p.winter=library[body.name+"Winter"];
                pose.action=string.IsNullOrEmpty(actionName)?null:body.Find(actionName);
                if(me)
                {
                    arrival = position;
                    pose.marked=r.ReadBoolean(); rivalTraveller=pose.marked?p:null; pose.runes=r.ReadByte(); int active=r.ReadSByte();
                    for(int i=0;i<FordSatchel.Size;i++) a.bag.RestorePocket(i,(FordItem)r.ReadByte(),r.ReadByte());
                    a.bag.RestoreSelection(active);
                    a.fedEnd=t+r.ReadSingle(); a.markEnd=t+r.ReadSingle(); a.markLength=r.ReadSingle(); a.markKind=(FordItem)r.ReadByte();
                    a.lungeReady=t+r.ReadSingle(); a.shotReady=t+r.ReadSingle();
                    if(initial || p!=localResident)
                    {
                        pose.heading="South"; pose.facing=Vector2.up; BindNetPose(p,pose);
                        previousFeet=cameraFocus=feet; cameraVelocity=lead=leadVelocity=Vector2.zero;
                    }
                    else
                    {
                        profession=job; runeCount=pose.runes; wolfForm=pose.wolf; morph=pose.morph; carriesWolfMark=pose.marked;
                        action=pose.action; actionStart=pose.actionAt;
                    }
                }
                else { a.bag.RestorePocket(0,equipped,equipped==FordItem.None?0:1); a.bag.RestoreSelection(0); }
                netPoses[p]=pose;
                if(!CouncilClearingOccupied) p.figure.enabled=netInSight.Contains(p) && !councilExiles.Contains(p);
            }
            int fires=r.ReadUInt16();
            for(int i=0;i<fires;i++)
            {
                bool lit=r.ReadBoolean(); if(i<torches.Count && lit!=torches[i].lit) SetTorchLit(torches[i],lit);
            }
            int altars=r.ReadUInt16();
            for(int i=0;i<altars;i++)
            {
                byte value=r.ReadByte(); var phase=(StonePhase)(value&7);
                float since=phase==StonePhase.Dormant?-20:t-r.ReadSingle();
                if(i>=stones.Count) continue;
                var s=stones[i]; s.phase=phase; s.since=since; s.debris=(value&8)!=0;
                if(s.figure && phase==StonePhase.Dormant) s.figure.enabled=false;
                if(s.remains) s.remains.enabled=s.debris;
            }
            IndexSolidAltars();
            NetReadGround(r,t,initial); NetReadCouncil(r,t); NetReadFauna(r); NetReadCraftState(r);
            if (fromPatrolBriefing && !CouncilActive && localResident != null && !ResidentFallen(localResident))
            {
                localResident.at = feet = previousFeet = predictedGround = cameraFocus = arrival;
                displayCorrection = cameraVelocity = lead = leadVelocity = Vector2.zero;
                UpdateCamera(0);
            }
            netBellKnown=stream.Position<stream.Length;
            netBellClue=netBellKnown?r.ReadByte():(byte)0;
            if(netBellClue!=0) netBellPoint=NetPoint(r);
            NetReadVillageExtensions(r,t);
            if(r.BaseStream.Position<r.BaseStream.Length) NetReadPatrols(r,t);
            else EndPatrols();
            if(wire>=3) NetReadSpeech(r,t);
            netCouncilReady = netCouncilVoters = 0;
            if (councilPhase == CouncilPhase.Discussion)
            {
                netTalkSeconds = ReadDiscussionLength(r);
                if (CouncilLocalSeat is CouncilSeat seat) seat.readyToVote = false;
                if (stream.Length - stream.Position >= 5)
                {
                    netCouncilReady = r.ReadByte();
                    netCouncilVoters = r.ReadByte();
                    bool ownReady = r.ReadBoolean();
                    councilDiscussionRevision = r.ReadUInt16();
                    if (CouncilLocalSeat is CouncilSeat own) own.readyToVote = ownReady;
                }
            }
            netReceived=true;
            vigilLastSnapshot=Time.realtimeSinceStartupAsDouble;
        }

        private static float ReadDiscussionLength(BinaryReader reader)
        {
            if(reader.BaseStream.Position==reader.BaseStream.Length) return LegacyTalkSeconds;
            int seconds=reader.ReadByte();
            return seconds>=1 && seconds<=120 ? seconds : LegacyTalkSeconds;
        }

        // F4 can admit someone from a solo watch, with a local companion, an NPC wolf, or a workbench open.
        // The incoming room owns the roster, pockets and special roles from its first frame.
        private void NetResetClientRoster(int count)
        {
            secondTraveller=watchHunter=rivalTraveller=null;
            otherPose=default; hunterIsWolf=secondMoving=false; showTravellerUntil=0;
            if(travellerBadge) travellerBadge.enabled=false;
            netInSight.Clear(); netPoses.Clear();
            while(residents.Count>count)
            {
                int i=residents.Count-1;
                var p=residents[i]; residents.RemoveAt(i);
                p.figure.enabled=p.breath.enabled=false;
                Destroy(p.figure.gameObject); Destroy(p.breath.gameObject);
            }
            ResetSatchelRound();
        }

        private void NetWriteCouncil(BinaryWriter w,Resident recipient,float t)
        {
            w.Write((byte)councilPhase); w.Write(councilTime); w.Write(councilLastDay); w.Write(councilDawns);
            w.Write(NetLeft(councilReadyAt,t)); w.Write(t-councilBeganAt); w.Write((byte)NetResidentId(councilCaller));
            w.Write((byte)NetResidentId(CouncilCondemned?.person)); w.Write((byte)NetResidentId(leverActor)); w.Write(councilTied);
            w.Write((byte)(CouncilActive?CouncilSeats.Count:0));
            if(CouncilActive) foreach(var s in CouncilSeats)
            {
                w.Write((byte)NetResidentId(s.person)); w.Write((byte)s.trade); w.Write((byte)s.likeness); w.Write(s.name);
                // Other ballots remain sealed. Positive sentinel counts a returned stone without identifying its target.
                w.Write((sbyte)(s.person==recipient ? s.ballot : s.ballot==Uncast ? Uncast : councilPhase==CouncilPhase.Verdict && s.ballot==Abstain ? Abstain : 0));
                // Words only travel in each participant's private delta.
                w.Write((byte)(councilPhase==CouncilPhase.Verdict?s.votes:0)); w.Write(""); w.Write(0f);
            }
            w.Write((byte)councilBays.Count);
            foreach(var b in councilBays)
            { w.Write((byte)NetResidentId(b.exile)); w.Write((byte)b.job); w.Write(b.day); w.Write(b.bones); w.Write(t-b.started); }
        }
        private void NetReadCouncil(BinaryReader r,float t)
        {
            var phase=(CouncilPhase)r.ReadByte(); var previous=councilPhase;
            if (previous == CouncilPhase.PatrolRinging && phase != previous) RestorePatrolRinger();
            councilPhase=phase; councilTime=r.ReadSingle(); councilLastDay=r.ReadInt32(); councilDawns=r.ReadInt32();
            councilReadyAt=t+r.ReadSingle(); councilBeganAt=t-r.ReadSingle(); councilCaller=NetResident(r.ReadByte());
            var condemned=NetResident(r.ReadByte()); var keeper=NetResident(r.ReadByte()); councilTied=r.ReadBoolean();
            int count=r.ReadByte();
            for(int i=0;i<count;i++)
            {
                var person=NetResident(r.ReadByte()); int trade=r.ReadByte(), likeness=r.ReadByte(); string display=r.ReadString();
                if(i>=CouncilSeats.Count) CouncilSeats.Add(new CouncilSeat());
                var s=CouncilSeats[i]; s.person=person; s.trade=trade; s.likeness=likeness; s.name=display; s.number=i+1;
                s.isTraveller=NetIsHuman(person); s.ballot=r.ReadSByte(); s.votes=r.ReadByte(); s.spoken=r.ReadString(); s.speechUntil=t+r.ReadSingle();
            }
            if(CouncilSeats.Count>count) CouncilSeats.RemoveRange(count,CouncilSeats.Count-count);
            CouncilCondemned=SeatFor(condemned);
            if(phase==CouncilPhase.None && previous!=phase) { FinishCouncilClearing(); CloseCouncilDraft(); }
            if((phase==CouncilPhase.Discussion || phase==CouncilPhase.Voting || phase==CouncilPhase.Verdict || phase==CouncilPhase.PatrolBriefing) && !CouncilClearingOccupied)
            {
                var people=new List<Resident>(count);
                foreach(var s in CouncilSeats) people.Add(s.person);
                BeginCouncilClearing(people);
            }
            int bays=r.ReadByte(); while(councilBays.Count<bays) AddCouncilBay();
            for(int i=0;i<bays;i++)
            {
                var b=councilBays[i]; var exile=NetResident(r.ReadByte()); int job=r.ReadByte(), day=r.ReadInt32();
                bool bones=r.ReadBoolean(); float age=r.ReadSingle();
                if(phase==CouncilPhase.Verdict && exile!=null && exile==condemned && b.exile==null)
                {
                    enactedBay=b; leverActor=keeper;
                    if(keeper!=null) PlanCouncilApproach(CouncilSeatPosition(keeper),b.at+new Vector2(11,16));
                }
                b.exile=exile; b.job=job; b.bones=bones; b.day=day; b.started=t-age;
            }
            if(phase==CouncilPhase.None && previous!=phase)
                foreach(var p in residents) p.figure.enabled=netInSight.Contains(p) && !councilExiles.Contains(p);
        }
    }
}
