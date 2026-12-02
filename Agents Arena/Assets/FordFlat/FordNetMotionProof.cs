using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using Unity.Netcode;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        [Serializable]
        private sealed class MotionProof
        {
            public bool passed;
            public string status;
            public int peer,localResident,roomPeers,frames,inputAcks,snapshots,steps,otherMovingPlayers;
            public double seconds;
            public float travelledPixels,inputToFirstMotionMs,displayFrameP50Ms,displayFrameP95Ms,displayFrameP99Ms,
                inputAckP50Ms,inputAckP95Ms,inputAckP99Ms,snapshotGapP50Ms,snapshotGapP95Ms,snapshotGapP99Ms,
                correctionP50Px,correctionP95Px,correctionP99Px,correctionMaxPx,inputBytesPerSec,snapshotBytesPerSec,
                transportRttP50Ms,transportRttP95Ms,serverInputResidenceP50Ms,serverInputResidenceP95Ms,
                serverQueueP50Ticks,serverQueueP95Ticks,clientUnacknowledgedP50Ticks,remotePlayoutP50Ms,remotePlayoutP95Ms;
        }
        private sealed class MotionProbe
        {
            internal string path;
            internal bool done,askedStart,quit;
            internal double waitAt=-1,began=-1,target=14,firstInput=-1;
            internal Vector2 last,axis;
            internal int inputsAt,bytesIn,bytesOut,lastAck,leg=-1,quorum=2;
            internal readonly List<float> frames=new(),acks=new(),errors=new(),deliveries=new();
            internal readonly List<float> rtts=new(),residence=new(),queues=new(),inflight=new(),playout=new();
            internal readonly Dictionary<int,Vector2> remoteOrigins=new();
            internal readonly HashSet<int> remoteMoved=new();
            internal readonly MotionProof receipt=new();
        }
        private bool motionProbeChecked;
        private MotionProbe proof;

        private void InitMotionProof()
        {
            motionProbeChecked=true;
            var args=Environment.GetCommandLineArgs();
            int option=Array.IndexOf(args,"--ford-motion-proof");
            if(option<0 || option+1>=args.Length) return;
            proof=new MotionProbe {path=Path.GetFullPath(args[option+1]),quit=Array.IndexOf(args,"--ford-proof-quit")>=0};
            int group=Array.IndexOf(args,"--ford-motion-quorum");
            if(group>=0 && group+1<args.Length && int.TryParse(args[group+1],out var quorum))
                proof.quorum=Math.Max(2,Math.Min(8,quorum));
            int duration=Array.IndexOf(args,"--ford-motion-seconds");
            if(duration>=0 && duration+1<args.Length && int.TryParse(args[duration+1],out var seconds))
                proof.target=Math.Max(4,Math.Min(240,seconds));
        }

        private void ObserveMotionAcknowledgement(FordMotionStats stats)
        {
            if(proof==null || proof.done || proof.began<0) return;
            if(stats.lastArrivalMilliseconds>0) proof.deliveries.Add(stats.lastArrivalMilliseconds);
            if(stats.acknowledged<=proof.lastAck) return;
            proof.lastAck=stats.acknowledged;
            proof.acks.Add(stats.ackMilliseconds);
            proof.errors.Add(stats.lastErrorPixels);
            var transport=NetworkManager.Singleton?.NetworkConfig.NetworkTransport;
            if(transport!=null)
            {
                float rtt=transport.GetCurrentRtt(NetworkManager.ServerClientId);
                if(rtt>0) proof.rtts.Add(rtt);
            }
            if(stats.serverInputResidenceMs>=0) proof.residence.Add(stats.serverInputResidenceMs);
            proof.queues.Add(stats.queuedInputs); proof.inflight.Add(stats.unacknowledged);
            proof.playout.Add(stats.remotePlayoutDelayMs);
        }
        private void TraceRemoteMotion(FordMotion.Pose pose)
        {
            if(proof==null || proof.done || proof.began<0) return;
            var resident=NetResident(pose.id);
            if(resident==null || !NetIsHuman(resident)) return;
            if(!proof.remoteOrigins.TryGetValue(pose.id,out var origin)) proof.remoteOrigins[pose.id]=pose.at;
            else if((pose.at-origin).sqrMagnitude>9) proof.remoteMoved.Add(pose.id);
        }

        private void StepMotionProof(float time,float dt)
        {
            if(!motionProbeChecked) InitMotionProof();
            if(proof==null || proof.done) return;
            double now=Time.realtimeSinceStartupAsDouble;
            if(proof.waitAt<0) proof.waitAt=now;
            if(proof.began<0)
            {
                if(now-proof.waitAt>100) { FinishMotionProof("Timed out waiting for two players and a running watch",now); return; }
                if(!motionSpawned || net.Peers.Length<proof.quorum) return;
                if(!WatchRunning)
                {
                    if(net.OwnerPeer==net.LocalPeer && !proof.askedStart)
                    {
                        NetSendCommand(NetStart);
                        proof.askedStart=true;
                    }
                    return;
                }
                if(OnlineMotionStats.acknowledged<3) return;
                proof.began=now; proof.last=feet; proof.inputsAt=clientMotionSeq;
                proof.bytesIn=OnlineMotionStats.receivedBytes; proof.bytesOut=OnlineMotionStats.sentBytes;
                proof.receipt.peer=net.LocalPeer;
            }
            var receipt=proof.receipt;
            receipt.frames++;
            proof.frames.Add(Time.unscaledDeltaTime*1000);
            float distance=Vector2.Distance(feet,proof.last);
            receipt.travelledPixels+=distance; proof.last=feet;
            if(receipt.inputToFirstMotionMs==0 && proof.firstInput>=0 && distance>.01f)
                receipt.inputToFirstMotionMs=(float)((now-proof.firstInput)*1000);
            double age=now-proof.began;
            int leg=(int)(age/.65);
            if(proof.leg!=leg)
            {
                // Head out, stop, turn and retrace the lane. Probe the real map at spawn so
                // the exercise also works in rooms whose starting points sit beside a fence.
                if((leg&3)==0)
                {
                    var desired=net.LocalPeer%2==0 ? Vector2.up : Vector2.right;
                    if((leg&4)!=0) desired=new Vector2(-desired.y,desired.x);
                    proof.axis=desired;
                    float best=-1;
                    for(int i=0;i<4;i++)
                    {
                        float runway=Vector2.Distance(feet,WalkOnPaths(feet,desired*42));
                        if(runway>best) { best=runway; proof.axis=desired; }
                        desired=new Vector2(-desired.y,desired.x);
                    }
                }
                NetTestDirection=(leg&3)==0 ? proof.axis : (leg&3)==2 ? -proof.axis : Vector2.zero;
                if(proof.firstInput<0) proof.firstInput=now;
                proof.leg=leg;
            }
            if(age>=proof.target)
                FinishMotionProof(receipt.travelledPixels>20 && proof.acks.Count>30 && proof.remoteMoved.Count>=proof.quorum-1 ?
                    "Two networked players moved and observed each other" : "Movement or peer observation was incomplete",now);
        }

        private static float MotionPercentile(List<float> samples,float percentile)
        {
            if(samples.Count==0) return 0;
            return samples[Mathf.Clamp(Mathf.CeilToInt(samples.Count*percentile)-1,0,samples.Count-1)];
        }
        private void FinishMotionProof(string status,double now)
        {
            proof.done=true;
            NetTestDirection=null;
            var r=proof.receipt;
            r.status=status;
            r.passed=status=="Two networked players moved and observed each other";
            r.seconds=proof.began>=0 ? now-proof.began : 0;
            r.localResident=ownMotionId; r.roomPeers=net.Peers.Length;
            r.inputAcks=proof.acks.Count; r.snapshots=proof.deliveries.Count;
            r.steps=clientMotionSeq-proof.inputsAt;r.otherMovingPlayers=proof.remoteMoved.Count;
            proof.frames.Sort(); proof.acks.Sort(); proof.errors.Sort(); proof.deliveries.Sort();
            proof.rtts.Sort(); proof.residence.Sort(); proof.queues.Sort(); proof.inflight.Sort(); proof.playout.Sort();
            r.transportRttP50Ms=MotionPercentile(proof.rtts,.5f); r.transportRttP95Ms=MotionPercentile(proof.rtts,.95f);
            r.serverInputResidenceP50Ms=MotionPercentile(proof.residence,.5f); r.serverInputResidenceP95Ms=MotionPercentile(proof.residence,.95f);
            r.serverQueueP50Ticks=MotionPercentile(proof.queues,.5f); r.serverQueueP95Ticks=MotionPercentile(proof.queues,.95f);
            r.clientUnacknowledgedP50Ticks=MotionPercentile(proof.inflight,.5f);
            r.remotePlayoutP50Ms=MotionPercentile(proof.playout,.5f); r.remotePlayoutP95Ms=MotionPercentile(proof.playout,.95f);
            r.displayFrameP50Ms=MotionPercentile(proof.frames,.5f); r.displayFrameP95Ms=MotionPercentile(proof.frames,.95f); r.displayFrameP99Ms=MotionPercentile(proof.frames,.99f);
            r.inputAckP50Ms=MotionPercentile(proof.acks,.5f); r.inputAckP95Ms=MotionPercentile(proof.acks,.95f); r.inputAckP99Ms=MotionPercentile(proof.acks,.99f);
            r.snapshotGapP50Ms=MotionPercentile(proof.deliveries,.5f); r.snapshotGapP95Ms=MotionPercentile(proof.deliveries,.95f); r.snapshotGapP99Ms=MotionPercentile(proof.deliveries,.99f);
            r.correctionP50Px=MotionPercentile(proof.errors,.5f);r.correctionP95Px=MotionPercentile(proof.errors,.95f);
            r.correctionP99Px=MotionPercentile(proof.errors,.99f);r.correctionMaxPx=MotionPercentile(proof.errors,1);
            r.inputBytesPerSec=(float)((OnlineMotionStats.sentBytes-proof.bytesOut)/Math.Max(.01,r.seconds));
            r.snapshotBytesPerSec=(float)((OnlineMotionStats.receivedBytes-proof.bytesIn)/Math.Max(.01,r.seconds));
            Directory.CreateDirectory(Path.GetDirectoryName(proof.path));
            File.WriteAllText(proof.path,JsonUtility.ToJson(r,true));
            Debug.Log("[Ford motion] "+status+"; receipt "+proof.path);
            if(proof.quit) Application.Quit(r.passed?0:1);
        }
    }
}
