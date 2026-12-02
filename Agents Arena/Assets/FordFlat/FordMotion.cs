using System;
using System.Runtime.InteropServices;
using UnityEngine;

namespace Actor.Presentation
{
    // Input is one map-space direction for one server tick. No client supplies a distance,
    // speed or clock delta. Recent ticks ride each datagram so one lost datagram is harmless.
    internal static class FordMotion
    {
        internal const int Hz = 30, Repeat = 4, History = 128, MaxActors = 48;
        internal const int RecoveryHistory=36, MaxDeferredTicks=24, MaxStepsPerTick=3;
        internal const float Step = 1f / Hz;
        internal const int Header = 20, Row = 12, InputHeader = 10;
        private const byte Version = 2;

        [StructLayout(LayoutKind.Explicit)]
        private struct Bits
        {
            [FieldOffset(0)] internal float f;
            [FieldOffset(0)] internal int i;
        }
        internal static void PutInt(byte[] b, int p, int n)
        {
            b[p]=(byte)n; b[p+1]=(byte)(n>>8); b[p+2]=(byte)(n>>16); b[p+3]=(byte)(n>>24);
        }
        internal static int GetInt(byte[] b, int p) => b[p] | (b[p+1]<<8) | (b[p+2]<<16) | (b[p+3]<<24);
        private static void PutFloat(byte[] b,int p,float x) => PutInt(b,p,new Bits{f=x}.i);
        private static float GetFloat(byte[] b,int p) => new Bits{i=GetInt(b,p)}.f;

        internal readonly struct Axis
        {
            internal readonly sbyte x,y;
            internal Axis(sbyte x,sbyte y) { this.x=x; this.y=y; }
            internal static Axis Of(Vector2 v)
            {
                v=Vector2.ClampMagnitude(v,1);
                return new Axis((sbyte)Mathf.RoundToInt(v.x*127),(sbyte)Mathf.RoundToInt(v.y*127));
            }
            internal Vector2 Direction => Vector2.ClampMagnitude(new Vector2(x/127f,y/127f),1);
        }

        internal struct Input
        {
            internal int seq;
            internal Axis axis;
            internal Vector2 end;
            internal float speed;
            internal double at;
        }

        internal static int WriteInputs(byte[] data,Input[] ring,int seq,int epoch,int repeat=Repeat)
        {
            int count=Math.Min(seq,Math.Max(1,Math.Min(repeat,RecoveryHistory)));
            data[0]=Version; PutInt(data,1,seq); data[5]=(byte)count; PutInt(data,6,epoch);
            for(int i=0;i<count;i++)
            {
                var v=ring[(seq-i)%History].axis;
                data[InputHeader+i*2]=unchecked((byte)v.x); data[InputHeader+1+i*2]=unchecked((byte)v.y);
            }
            return InputHeader+count*2;
        }
        internal sealed class Inbox
        {
            private readonly Input[] ring=new Input[History];
            internal int ack,latest,guessed;
            private Axis prior;
            internal float residenceMs;
            private int unspentTicks,quietTicks;
            private float previousSpeed;

            internal bool Offer(byte[] b,int n,int epoch,double now=0)
            {
                if(b==null || n>b.Length || n<InputHeader+2 || b[0]!=Version || GetInt(b,6)!=epoch) return false;
                int seq=GetInt(b,1), count=b[5];
                if(seq<=ack || seq>int.MaxValue-History || count<1 || count>RecoveryHistory ||
                    count>seq || n!=InputHeader+count*2 || (latest>0 && seq>latest+History*4)) return false;
                // A returning client can resume its sequence without receiving free simulation time.
                if(latest==0) ack=seq-count;
                for(int i=count-1;i>=0;i--)
                {
                    int s=seq-i;
                    if(s<=ack || s<=latest-History || ring[s%History].seq==s) continue;
                    ring[s%History]=new Input{seq=s,at=now,axis=new Axis(unchecked((sbyte)b[InputHeader+i*2]),unchecked((sbyte)b[InputHeader+1+i*2]))};
                }
                latest=Math.Max(latest,seq);
                return true;
            }

            // Only simulation time that actually elapsed without input may be repaid.
            // A server-side change of movement permission or speed invalidates that time.
            internal int ReadTick(Axis[] steps,float speed,double now)
            {
                if(speed!=previousSpeed || speed<=0) unspentTicks=0;
                previousSpeed=speed;
                if(latest<=ack)
                {
                    quietTicks=Math.Min(quietTicks+1,RecoveryHistory);
                    if(quietTicks>=RecoveryHistory) unspentTicks=0;
                    else if(latest>0 && speed>0) unspentTicks=Math.Min(MaxDeferredTicks,unspentTicks+1);
                    return 0;
                }
                quietTicks=0;
                int budget=1+Math.Min(unspentTicks,MaxStepsPerTick-1);
                int count=0;
                while(count<budget && latest>ack)
                    steps[count++]=Consume(now,unspentTicks);
                unspentTicks=Math.Max(0,unspentTicks-(count-1));
                if(latest==ack) unspentTicks=0;
                return count;
            }

            internal Axis Consume(double now=0,int deferred=0)
            {
                if(latest<=ack) return default;
                // Repeated stationary commands need no simulation. Removing them in front
                // of a newly received turn prevents a jitter burst adding permanent latency.
                while(latest-ack>1 && prior.x==0 && prior.y==0)
                {
                    var idle=ring[(ack+1)%History];
                    if(idle.seq!=ack+1 || idle.axis.x!=0 || idle.axis.y!=0) break;
                    ack++;
                }
                // Bound input latency after a stall; discarded inputs never grant extra movement.
                if(latest-ack>deferred+6) ack=latest-deferred-3;
                int seq=++ack;
                var next=ring[seq%History];
                if(next.seq==seq)
                {
                    residenceMs=(float)Math.Max(0,(now-next.at)*1000);
                    prior=next.axis; guessed=0; return prior;
                }
                residenceMs=-1;
                guessed++;
                return guessed<=2 ? prior : default;
            }
        }

        internal struct Pose
        {
            internal int id,tick;
            internal Vector2 at,face;
            internal bool moving;
        }
        internal static void BeginState(byte[] b,int tick,int count,int epoch)
        {
            b[0]=Version; PutInt(b,1,tick); b[9]=(byte)count; PutInt(b,10,epoch);
        }
        internal static bool ReadHeader(byte[] b,int n,int epoch,out int tick,out int ack,out int count)
        {
            tick=ack=count=0;
            if(b==null || n<Header || n>b.Length || b[0]!=Version || GetInt(b,10)!=epoch) return false;
            tick=GetInt(b,1); ack=GetInt(b,5); count=b[9];
            return tick>0 && ack>=0 && count<=MaxActors && n==Header+count*Row;
        }
        internal static void WriteRow(byte[] b,int i,Pose p)
        {
            int o=Header+i*Row;
            var axis=Axis.Of(p.face);
            b[o]=(byte)p.id; PutFloat(b,o+1,p.at.x); PutFloat(b,o+5,p.at.y);
            b[o+9]=unchecked((byte)axis.x); b[o+10]=unchecked((byte)axis.y);
            b[o+11]=p.moving ? (byte)1 : (byte)0;
        }
        internal static bool ReadRow(byte[] b,int i,int tick,out Pose pose)
        {
            int o=Header+i*Row;
            pose=new Pose{id=b[o],tick=tick,at=new Vector2(GetFloat(b,o+1),GetFloat(b,o+5)),
                face=new Axis(unchecked((sbyte)b[o+9]),unchecked((sbyte)b[o+10])).Direction,moving=b[o+11]!=0};
            return pose.id>0 && pose.id<=MaxActors && pose.at.x>=0 && pose.at.y>=0 &&
                pose.at.x<65536 && pose.at.y<65536 && b[o+11]<=1;
        }

        // Render a short distance behind the server; late/lost updates can extrapolate at
        // most one tick and only up to the last accepted velocity. Teleports do not smear.
        internal sealed class Track
        {
            private readonly Pose[] samples=new Pose[12];
            private int count,head;
            internal int LatestTick => count==0 ? 0 : samples[head].tick;
            internal void Push(Pose p)
            {
                if(count>0 && p.tick<=samples[head].tick) return;
                if(count>0 && (p.at-samples[head].at).sqrMagnitude>32*32) count=0;
                head=(head+1)%samples.Length; samples[head]=p; count=Math.Min(count+1,samples.Length);
            }
            internal bool Sample(double tick,out Pose result)
            {
                result=default;
                if(count==0) return false;
                result=samples[head];
                for(int i=1;i<count;i++)
                {
                    var old=samples[(head+samples.Length-i)%samples.Length];
                    if(old.tick<=tick)
                    {
                        double t=(tick-old.tick)/(result.tick-old.tick);
                        if(t<=1) result.at=Vector2.Lerp(old.at,result.at,(float)t);
                        else if(result.moving && i==1)
                        {
                            float over=Mathf.Clamp((float)(tick-result.tick),0,1);
                            result.at+=Vector2.ClampMagnitude((result.at-old.at)/(result.tick-old.tick),6)*over;
                        }
                        return true;
                    }
                    result=old;
                }
                return true;
            }
        }

        internal sealed class Playout
        {
            private bool initialized;
            private double anchor, previousArrival, jitter;
            private int last;
            internal double DelayTicks => Math.Max(1.15,Math.Min(4,.95+jitter*2));
            internal double At(double now) => (now-anchor)*Hz-DelayTicks;
            internal bool Receive(int tick,double now)
            {
                if(initialized && tick<=last) return false;
                double candidate=now-tick/(double)Hz;
                if(!initialized || now-previousArrival>1)
                {
                    anchor=candidate; jitter=0; initialized=true;
                }
                else
                {
                    double gap=Math.Abs((now-previousArrival)*Hz-(tick-last));
                    jitter+=.1*(gap-jitter);
                    // Earliest arriving packets represent the clock best; drift upward is gradual.
                    anchor+=Math.Max(-.012,Math.Min(.001,(candidate-anchor)*.08));
                }
                previousArrival=now; last=tick;
                return true;
            }
        }
    }
}
