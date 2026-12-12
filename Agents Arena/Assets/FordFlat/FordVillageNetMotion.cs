using System;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private sealed class NetGait
        {
            internal Vector2 previous,face=Vector2.up;
            internal float walk, idle;
            internal bool placed,moving;
            internal readonly FordMotion.Track track=new();
        }
        private FordNetSession motionSession;
        private readonly FordMotion.Input[] motionHistory=new FordMotion.Input[FordMotion.History];
        private readonly FordMotion.Inbox[] motionInbox=new FordMotion.Inbox[FordMotion.MaxActors+1];
        private readonly NetGait[] networkGaits=new NetGait[FordMotion.MaxActors+1];
        private readonly byte[] motionCommand=new byte[FordMotion.InputHeader+FordMotion.RecoveryHistory*2];
        private readonly FordMotion.Axis[] motionSteps=new FordMotion.Axis[FordMotion.MaxStepsPerTick];
        private readonly FordMotion.Pose[] authorityPoses=new FordMotion.Pose[FordMotion.MaxActors];
        private readonly int[] lastMotionInterest=new int[FordMotion.MaxActors+1];
        private readonly byte[] motionFrame=new byte[FordMotion.Header+FordMotion.MaxActors*FordMotion.Row];
        private FordMotion.Playout motionClock=new();
        private int serverMotionTick,clientMotionSeq,clientMotionAck,ownMotionId=-1;
        private float motionAccumulator;
        private Vector2 predictedGround,displayCorrection;
        public Vector2? NetTestDirection { get; set; }

        public struct FordMotionStats
        {
            public int received,sentBytes,receivedBytes,localResidentId,serverTick,acknowledged,peers,remoteActors,queuedInputs,unacknowledged;
            public float ackMilliseconds,lastErrorPixels,maxErrorPixels,lastArrivalMilliseconds,serverInputResidenceMs,remotePlayoutDelayMs;
            public Vector2 localGround;
        }
        public FordMotionStats OnlineMotionStats { get; private set; }
        private double lastMotionPacket,lastMotionAckTime;
        private bool motionSpawned;

        private void NetStopMovement()
        {
            if(motionSession!=null)
            {
                DetachGameProof(motionSession);
                motionSession.MoveInput-=ReceiveMotionInput;
                motionSession.MoveState-=ReceiveMotionState;
                motionSession.PeerLeft-=ForgetMotionPeer;
            }
            motionSession=null;
            Array.Clear(motionInbox,0,motionInbox.Length);
            Array.Clear(networkGaits,0,networkGaits.Length);
            Array.Clear(motionHistory,0,motionHistory.Length);
            Array.Clear(lastMotionInterest,0,lastMotionInterest.Length);
            serverMotionTick=clientMotionSeq=clientMotionAck=0;
            lastMotionPacket=lastMotionAckTime=motionAccumulator=0;
            displayCorrection=Vector2.zero;
            ownMotionId=-1;
            motionSpawned=false;
            motionClock=new FordMotion.Playout();
            OnlineMotionStats=default;
        }

        private void AttachMovement(FordNetSession session)
        {
            if(motionSession==session) return;
            NetStopMovement();
            motionSession=session;
            if(session==null) return;
            AttachGameProof(session);
            session.MoveInput+=ReceiveMotionInput;
            session.MoveState+=ReceiveMotionState;
            session.PeerLeft+=ForgetMotionPeer;
        }
        private void ForgetMotionPeer(int peer)
        {
            if(peer>0 && peer<motionInbox.Length) motionInbox[peer]=null;
        }
        private NetGait Gait(int id) => networkGaits[id] ??= new NetGait();
        private bool NetOwnsResidentPose(Resident person) => motionSession!=null &&
            (!motionSession.IsAuthority || NetIsHuman(person)) && !NetMotionSuppressed(person);
        private bool NetResidentMoving(Resident person)
        {
            int id=NetResidentId(person);
            return id>0 && id<networkGaits.Length && networkGaits[id]?.moving==true;
        }

        private void ReceiveMotionInput(int peer,byte[] data,int count)
        {
            if(motionSession==null || !motionSession.IsAuthority || peer<1 || peer>=motionInbox.Length ||
                NetPeerResident(peer)<=0) return;
            (motionInbox[peer]??=new FordMotion.Inbox()).Offer(data,count,netRound,Time.realtimeSinceStartupAsDouble);
        }

        private void ReceiveMotionState(byte[] packet,int length)
        {
            if(motionSession==null || motionSession.IsAuthority ||
                !FordMotion.ReadHeader(packet,length,netRound,out var tick,out var ack,out var count)) return;
            int own=NetPeerResident(motionSession.LocalPeer);
            if(own<1) return;
            double now=Time.realtimeSinceStartupAsDouble;
            if(!motionClock.Receive(tick,now)) return;
            var stats=OnlineMotionStats;
            stats.received++;
            stats.receivedBytes+=length;
            stats.lastArrivalMilliseconds=lastMotionPacket>0 ? (float)((now-lastMotionPacket)*1000) : 0;
            lastMotionPacket=now;
            stats.serverTick=tick;
            stats.queuedInputs=Math.Max(0,FordMotion.GetInt(packet,14)-ack);
            stats.unacknowledged=Math.Max(0,clientMotionSeq-ack);
            int hold=packet[18]|(packet[19]<<8);
            stats.serverInputResidenceMs=hold==65535 ? -1 : hold*.25f;
            stats.remotePlayoutDelayMs=(float)(motionClock.DelayTicks*1000/FordMotion.Hz);
            stats.localResidentId=own;
            stats.peers=motionSession.Peers.Length;
            stats.remoteActors=0;
            for(int i=0;i<count;i++)
            {
                if(!FordMotion.ReadRow(packet,i,tick,out var pose)) continue;
                lastMotionInterest[pose.id]=tick;
                if(pose.id==own)
                {
                    if(!motionSpawned || ownMotionId!=own)
                    {
                        predictedGround=pose.at;
                        displayCorrection=Vector2.zero;
                        ownMotionId=own;
                        motionSpawned=true;
                        feet=previousFeet=cameraFocus=pose.at;
                        localResident.at=pose.at;
                        cameraVelocity=lead=leadVelocity=Vector2.zero;
                        if(pose.face.sqrMagnitude>.01f) worldHeading=pose.face;
                    }
                    ReconcileMovement(pose,ack,now,ref stats);
                }
                else
                {
                    Gait(pose.id).track.Push(pose);
                    stats.remoteActors++;
                    TraceRemoteMotion(pose);
                }
            }
            for(int id=1;id<networkGaits.Length;id++)
                if(id!=own && networkGaits[id]!=null && lastMotionInterest[id]!=tick)
                    networkGaits[id]=null;
            OnlineMotionStats=stats;
            ObserveMotionAcknowledgement(stats);
        }

        private void ReconcileMovement(FordMotion.Pose pose,int ack,double now,ref FordMotionStats stats)
        {
            if(ack<clientMotionAck || ack>clientMotionSeq) return;
            if(ack>clientMotionAck)
            {
                lastMotionAckTime=now;
                var frame=motionHistory[ack%FordMotion.History];
                if(frame.seq==ack)
                {
                    stats.lastErrorPixels=Vector2.Distance(frame.end,pose.at);
                    stats.maxErrorPixels=Mathf.Max(stats.maxErrorPixels,stats.lastErrorPixels);
                    stats.ackMilliseconds=(float)((now-frame.at)*1000);
                }
            }
            clientMotionAck=ack;
            stats.acknowledged=ack;
            int pending=clientMotionSeq-ack;
            Vector2 rebuilt=pose.at;
            float allowed=NetActorSpeed(localResident);
            if(pending>=FordMotion.History)
            {
                // No corresponding inputs survived. Rebase and wait for fresh acknowledged history.
                predictedGround=pose.at;
                displayCorrection=Vector2.zero;
                return;
            }
            for(int sequence=ack+1;sequence<=clientMotionSeq;sequence++)
            {
                ref var input=ref motionHistory[sequence%FordMotion.History];
                float speed=allowed<=0 ? 0 : input.speed;
                if(speed>0) rebuilt=AdvanceMap(rebuilt,input.axis,speed);
                input.end=rebuilt;
            }
            displayCorrection+=predictedGround-rebuilt;
            float correctionSize=displayCorrection.sqrMagnitude;
            if(correctionSize>64*64 || allowed<=0 || correctionSize>.01f && !OpenSegment(rebuilt,rebuilt+displayCorrection))
                displayCorrection=Vector2.zero;
            predictedGround=rebuilt;
        }

        private Vector2 AdvanceMap(Vector2 from,FordMotion.Axis axis,float speed)
        {
            if(speed<=0 || axis.x==0 && axis.y==0) return from;
            return WalkOnPaths(from,axis.Direction*(speed*FordMotion.Step));
        }

        private void NetStepMovement(float time,float dt,bool acceptLocalKeys)
        {
            var session=FordNetSession.Active;
            AttachMovement(session);
            if(session==null) return;
            RunGameProof();
            float elapsed=Mathf.Clamp(dt,0,.2f);
            motionAccumulator+=elapsed;
            if(session.IsAuthority)
            {
                while(motionAccumulator>=FordMotion.Step)
                {
                    motionAccumulator-=FordMotion.Step;
                    SimulateMotionTick(session,motionAccumulator<FordMotion.Step);
                }
                return;
            }
            StepMotionProof(time,dt);
            if(!session.IsClientReady || !motionSpawned) { motionAccumulator=0; return; }
            previousFeet=feet;
            var input=acceptLocalKeys && !CraftOpen && !HudConsumesInput && !CouncilActive ?
                FordMotion.Axis.Of(vigilControl ? VigilDirection() : NetTestDirection ?? ReadNetworkDirection()) : default;
            float speed=NetActorSpeed(localResident);
            var stats=OnlineMotionStats;
            while(motionAccumulator>=FordMotion.Step)
            {
                motionAccumulator-=FordMotion.Step;
                predictedGround=AdvanceMap(predictedGround,input,speed);
                int seq=++clientMotionSeq;
                motionHistory[seq%FordMotion.History]=new FordMotion.Input{
                    seq=seq,axis=input,speed=speed,end=predictedGround,at=Time.realtimeSinceStartupAsDouble};
                // Most datagrams need just four directions. When acknowledgement stalls,
                // carry the remaining unconfirmed input across a short Wi-Fi interruption.
                int repeat=lastMotionAckTime>0 && Time.realtimeSinceStartupAsDouble-lastMotionAckTime>.1
                    ? Math.Max(FordMotion.Repeat,seq-clientMotionAck) : FordMotion.Repeat;
                int n=FordMotion.WriteInputs(motionCommand,motionHistory,seq,netRound,repeat);
                session.SendMove(motionCommand,n);
                stats.sentBytes+=n;
            }
            // Predict even the fraction of the tick since the last upload. A 120 Hz screen
            // receives a new position every frame; input does not wait on a network tick.
            Vector2 between=predictedGround;
            if(speed>0 && (input.x!=0 || input.y!=0))
                between=WalkOnPaths(between,input.Direction*(speed*motionAccumulator));
            float remaining=displayCorrection.magnitude;
            if(remaining>0)
                displayCorrection=Vector2.MoveTowards(displayCorrection,Vector2.zero,Mathf.Min(remaining*(1-Mathf.Exp(-elapsed*18)),150*elapsed));
            if(displayCorrection.sqrMagnitude<.0001f) displayCorrection=Vector2.zero;
            feet=displayCorrection==Vector2.zero ? between : WalkOnPaths(between,displayCorrection);
            localResident.at=feet;
            if(input.x!=0 || input.y!=0) worldHeading=input.Direction;
            DrawMovingResident(localResident,ownMotionId,feet,worldHeading,time,elapsed);
            heading=localResident.facing;
            int peers=session.Peers.Length;
            double playback=motionClock.At(Time.realtimeSinceStartupAsDouble);
            for(int id=1;id<networkGaits.Length;id++)
            {
                if(id==ownMotionId || networkGaits[id]==null || !networkGaits[id].track.Sample(playback,out var pose)) continue;
                var actor=NetResident(id);
                if(actor==null) continue;
                actor.at=pose.at;
                DrawMovingResident(actor,id,pose.at,pose.face,time,elapsed);
            }
            stats.peers=peers; stats.localGround=feet;
            OnlineMotionStats=stats;
        }

        private Vector2 ReadNetworkDirection()
        {
#if UNITY_ANDROID || UNITY_EDITOR
            if(mobileTouch!=null && mobileTouch.Stick!=Vector2.zero) return FromScreen(mobileTouch.Stick);
#endif
            var key=Keyboard.current;
            if(key==null) return Vector2.zero;
            int x=(key.dKey.isPressed || key.rightArrowKey.isPressed ? 1 : 0)-(key.aKey.isPressed || key.leftArrowKey.isPressed ? 1 : 0);
            int y=(key.sKey.isPressed || key.downArrowKey.isPressed ? 1 : 0)-(key.wKey.isPressed || key.upArrowKey.isPressed ? 1 : 0);
            return FromScreen(new Vector2(x,y).normalized);
        }

        private void SimulateMotionTick(FordNetSession session,bool publish)
        {
            serverMotionTick++;
            foreach(int peer in session.Peers)
            {
                int id=NetPeerResident(peer);
                if(id<1 || id>FordMotion.MaxActors || peer<1 || peer>=motionInbox.Length) continue;
                var person=NetResident(id);
                if(person==null) continue;
                float speed=NetActorSpeed(person);
                int steps=motionInbox[peer]?.ReadTick(motionSteps,speed,Time.realtimeSinceStartupAsDouble) ?? 0;
                var g=Gait(id);
                Vector2 old=person.at;
                for(int i=0;i<steps;i++)
                {
                    var axis=motionSteps[i];
                    person.at=AdvanceMap(person.at,axis,speed);
                    if(axis.x!=0 || axis.y!=0) g.face=axis.Direction;
                }
                g.moving=(person.at-old).sqrMagnitude>.0001f;
                person.facing=FacingFire(ToScreen(g.face));
                // Drops, snares and work actions read the same authoritative heading later
                // through WithNetPeer, including when another resident is the host's local body.
                if(netPoses.TryGetValue(person,out var pose) && (pose.facing!=g.face || pose.heading!=person.facing))
                {
                    pose.facing=g.face; pose.heading=person.facing; netPoses[person]=pose;
                }
                if(person==localResident) { previousFeet=feet; feet=person.at; worldHeading=g.face; heading=person.facing; }
            }
            if(!publish || session.Peers.Length==0) return;
            int count=0;
            foreach(var resident in residents)
            {
                int id=NetResidentId(resident);
                if(id<=0 || id>FordMotion.MaxActors || count>=FordMotion.MaxActors) continue;
                var g=Gait(id);
                Vector2 diff=resident.at-g.previous;
                if(!NetIsHuman(resident))
                {
                    g.moving=g.placed && diff.sqrMagnitude>.0001f;
                    if(resident==watchHunter && hunterDirection.sqrMagnitude>.001f) g.face=hunterDirection.normalized;
                    else if(g.moving) g.face=diff.normalized;
                    else if(!g.placed) g.face=FromScreen(resident.facing switch {
                        "North"=>Vector2.down,"South"=>Vector2.up,"West"=>Vector2.left,_=>Vector2.right});
                }
                g.previous=resident.at;
                g.placed=true;
                authorityPoses[count++]=new FordMotion.Pose{id=id,at=resident.at,face=g.face,moving=g.moving};
            }
            foreach(int peer in session.Peers)
            {
                if(peer<1 || peer>=motionInbox.Length) continue;
                var observer=NetResident(NetPeerResident(peer));
                if(observer==null) continue;
                int visible=0;
                for(int i=0;i<count;i++)
                {
                    var pose=authorityPoses[i];
                    var subject=NetResident(pose.id);
                    if(subject!=observer && !NetObservable(observer,subject)) continue;
                    FordMotion.WriteRow(motionFrame,visible++,pose);
                }
                FordMotion.BeginState(motionFrame,serverMotionTick,visible,netRound);
                var inbox=motionInbox[peer];
                FordMotion.PutInt(motionFrame,5,inbox?.ack ?? 0);
                FordMotion.PutInt(motionFrame,14,inbox?.latest ?? 0);
                int hold=inbox==null || inbox.residenceMs<0 ? 65535 : Mathf.Clamp(Mathf.RoundToInt(inbox.residenceMs*4),0,65534);
                motionFrame[18]=(byte)hold; motionFrame[19]=(byte)(hold>>8);
                session.SendMoveState(peer,motionFrame,FordMotion.Header+FordMotion.Row*visible);
            }
        }

        private void DrawMovingResident(Resident person,int id,Vector2 at,Vector2 face,float time,float dt)
        {
            var gait=Gait(id);
            float dist=gait.placed ? Vector2.Distance(gait.previous,at) : 0;
            gait.previous=at;
            gait.placed=true;
            gait.moving=dist>.001f;
            if(face.sqrMagnitude>.001f) gait.face=face;
            person.facing=FacingFire(ToScreen(gait.face));
            PoseFigure(person.figure,at);
            if(NetMotionSuppressed(person)) return;
            bool wolf=NetActorWolf(person);
            string costume=wolf ? (person.role.name=="Vampire" ? "Vampire" : "Werewolf") : Professions[Mathf.Clamp(NetActorTrade(person),0,5)];
            var body=library[costume];
            if(person.role!=body) { person.role=body; person.winter=library[costume+"Winter"]; }
            gait.walk=gait.moving ? gait.walk+dist/(wolf?94:78) : 0;
            gait.idle=gait.moving ? 0 : gait.idle+dt;
            int view=person.facing switch { "North"=>0,"East"=>1,"South"=>2,_=>3 };
            string cue=(gait.moving ? wolf ? NetRun : NetWalk : NetIdle)[view];
            SetDrawing(person.figure,body.Find(cue).At(gait.moving ? gait.walk : gait.idle));
        }
        private static readonly string[] NetIdle={"IdleNorth","IdleEast","IdleSouth","IdleWest"};
        private static readonly string[] NetWalk={"WalkNorth","WalkEast","WalkSouth","WalkWest"};
        private static readonly string[] NetRun={"RunNorth","RunEast","RunSouth","RunWest"};
    }
}
