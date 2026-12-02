#if UNITY_EDITOR || FORD_MOTION_STANDALONE
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public static class FordMotionVerification
    {
        public static void Run()
        {
            void Check(bool result,string name)
            {
                if(!result) throw new InvalidOperationException(name);
                Console.WriteLine("PASS "+name);
            }
            const int round=17;
            var ring=new FordMotion.Input[FordMotion.History];
            var bytes=new byte[FordMotion.InputHeader+FordMotion.RecoveryHistory*2];
            int Make(int seq,Vector2 direction,int history=FordMotion.Repeat)
            {
                ring[seq%ring.Length]=new FordMotion.Input{seq=seq,axis=FordMotion.Axis.Of(direction)};
                return FordMotion.WriteInputs(bytes,ring,seq,round,history);
            }
            var inbox=new FordMotion.Inbox();
            int n=Make(1,Vector2.right);
            Check(!inbox.Offer(bytes,n,round+1),"Inputs from a prior match are rejected");
            Check(!inbox.Offer(bytes,n-1,round),"Truncated input is rejected");
            Check(inbox.Offer(bytes,n,round),"First fixed-tick input is accepted");
            Make(2,Vector2.up);
            n=Make(3,Vector2.left);
            Check(inbox.Offer(bytes,n,round),"Most recent input packet carries lost directions");
            Check(inbox.Consume().x==127 && inbox.Consume().y==127 && inbox.Consume().x==-127,
                "Dropped packet recovers exact three-tick movement and switch of direction");
            Check(!inbox.Offer(bytes,n,round) && inbox.Consume().Direction==Vector2.zero,"Reordering and duplicates grant no extra steps");
            var fresh=new FordMotion.Inbox();
            n=Make(1,Vector2.right); fresh.Offer(bytes,n,round,10);
            Check(fresh.Consume(10.007).x==127 && Math.Abs(fresh.residenceMs-7)<.01,
                "Fresh input moves on the very next server tick without waiting for a second packet");
            fresh=new FordMotion.Inbox();
            n=Make(1,Vector2.zero); fresh.Offer(bytes,n,round,10);
            n=Make(2,Vector2.zero); fresh.Offer(bytes,n,round,10.01);
            n=Make(3,Vector2.up); fresh.Offer(bytes,n,round,10.02);
            fresh.Offer(bytes,n,round,10.026);
            Check(fresh.Consume(10.03).y==127 && fresh.ack==3 && Math.Abs(fresh.residenceMs-10)<.01,
                "A queued turn starts after redundant stationary ticks; hold time uses its first arrival");
            Check(FordMotion.Axis.Of(Vector2.one*250).Direction.magnitude<=1.00001f,"Diagonal movement obeys the authority speed");
            var state=new byte[FordMotion.Header+FordMotion.Row*2];
            FordMotion.BeginState(state,11,2,round);
            var first=new FordMotion.Pose{id=3,tick=11,at=new Vector2(1001.0625f,947.375f),face=Vector2.left,moving=true};
            FordMotion.WriteRow(state,0,first);
            var second=first; second.id=5; FordMotion.WriteRow(state,1,second);
            FordMotion.PutInt(state,5,99);
            Check(FordMotion.ReadHeader(state,state.Length,round,out var tick,out var ack,out var count) && tick==11 && ack==99 && count==2 &&
                !FordMotion.ReadHeader(state,state.Length-1,round,out _,out _,out _) &&
                !FordMotion.ReadHeader(state,state.Length,round+1,out _,out _,out _),"Whole epoch-scoped snapshots carry server tick, input ack and exact actor count");
            Check(FordMotion.ReadRow(state,0,11,out var read) && read.at==first.at && read.face==first.face && read.moving && read.id==3,
                "Map coordinates retain subpixel accuracy and peer identity");
            byte[] bad=(byte[])state.Clone(); FordMotion.PutInt(bad,FordMotion.Header+1,0x7fc00000);
            Check(!FordMotion.ReadRow(bad,0,11,out _),"Non-finite coordinates are discarded");
            var track=new FordMotion.Track();
            for(int t=50;t<=56;t++) track.Push(new FordMotion.Pose{tick=t,at=new Vector2(t,0),moving=true});
            track.Push(new FordMotion.Pose{tick=50,at=Vector2.zero});
            track.Sample(53.5,out var mid);
            track.Sample(79,out var late);
            Check(mid.at.x==53.5f && late.at.x==57,"Remote poses interpolate without overtaking and extrapolate no more than one tick");
            track.Push(new FordMotion.Pose{tick=57,at=new Vector2(680,849)});
            track.Sample(54,out var warp);
            Check(warp.at==new Vector2(680,849),"Teleports discard stale interpolation history");
            var steps=new FordMotion.Axis[FordMotion.MaxStepsPerTick];
            foreach(int loss in new[]{0,5,15})
            {
                var rng=new System.Random(2026+loss);
                inbox=new FordMotion.Inbox(); int packets=0,ticksMoved=0;
                var delivery=new List<(int at,byte[] data,int length)>();
                int highestAck=0;
                for(int t=1;t<650;t++)
                {
                    n=Make(t,t<=600 ? Vector2.right : Vector2.zero);
                    if(rng.Next(100)>=loss) delivery.Add((t+3+rng.Next(3),(byte[])bytes.Clone(),n));
                    for(int k=delivery.Count-1;k>=0;k--)
                    {
                        var item=delivery[k]; if(item.at>t) continue;
                        if(inbox.Offer(item.data,item.length,round)) packets++;
                        delivery.RemoveAt(k);
                    }
                    int run=inbox.ReadTick(steps,78,t/30d);
                    for(int j=0;j<run;j++)
                    {
                        if(steps[j].x==127) ticksMoved++;
                        if(steps[j].Direction.sqrMagnitude>1.00001f) throw new InvalidOperationException("movement limit");
                    }
                    if(inbox.ack<highestAck || ticksMoved>t) throw new InvalidOperationException("elapsed tick budget");
                    highestAck=inbox.ack;
                }
                Check(ticksMoved>580 && ticksMoved<=600 && highestAck>=640 && packets>350,
                    $"30 Hz simulation with {loss}% loss, 100–167 ms one-way delays and reordering preserved {ticksMoved}/600 movement ticks and stopped");
            }
            var directions=new[]{Vector2.right,Vector2.up,Vector2.left,Vector2.down,Vector2.zero};
            foreach(int outage in new[]{1,8,19,23})
            {
                fresh=new FordMotion.Inbox();
                var ideal=Vector2.zero; var actual=Vector2.zero; int simulated=0,held=0;
                for(int tickIndex=1;tickIndex<=70;tickIndex++)
                {
                    Vector2 axis=directions[((tickIndex-1)/5)%directions.Length];
                    ideal+=axis;
                    n=Make(tickIndex,axis,FordMotion.RecoveryHistory);
                    bool gap=tickIndex>=10 && tickIndex<10+outage;
                    if(!gap) fresh.Offer(bytes,n,round,tickIndex/30d);
                    int run=fresh.ReadTick(steps,78,tickIndex/30d);
                    simulated+=run;
                    if(gap) held+=run;
                    if(run>FordMotion.MaxStepsPerTick || simulated>tickIndex) throw new InvalidOperationException("recovery budget");
                    for(int j=0;j<run;j++) actual+=steps[j].Direction;
                }
                Check(actual==ideal && held==0 && fresh.ack==70,$"After {outage} lost ticks, every turn and stop is recovered within elapsed authority time");
            }
            foreach(bool immobilized in new[]{false,true})
            {
                fresh=new FordMotion.Inbox(); n=Make(1,Vector2.right); fresh.Offer(bytes,n,round);
                fresh.ReadTick(steps,78,0);
                int silence=immobilized ? 17 : 90;
                for(int t=2;t<=silence;t++) { Make(t,Vector2.right); fresh.ReadTick(steps,immobilized && t==silence ? 0:78,t/30d); }
                n=Make(silence+1,Vector2.right,FordMotion.RecoveryHistory); fresh.Offer(bytes,n,round);
                Check(fresh.ReadTick(steps,78,4)==1 && fresh.ack>=silence-2,immobilized ?
                    "An intervening movement lock discards catch-up credit" : "A long disconnected peer cannot bank old movement");
            }
        }
    }
}
#endif
