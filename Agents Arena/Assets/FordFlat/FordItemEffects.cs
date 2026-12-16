using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        const float SaltSeconds=27, BreadSeconds=22, MarkStep=8, PrintLife=6.4f, SaltPrintLife=9.5f;
        const int PrintsPerResident=12, PrintCapacity=144;
        private sealed class MarkPrint
        {
            public Resident walker;
            public Vector2 at, direction;
            public SpriteRenderer ink;
            public float born;
            public bool rightBoot, paw;
            public FordItem kind;
        }
        private sealed class WatchSnare
        {
            public Resident setter;
            public Vector2 at;
            public SpriteRenderer ink;
            public float laid, sprung=-1;
            public bool setterLeft;
        }
        private sealed class DustCircle
        {
            public Resident sower;
            public readonly HashSet<Resident> touched=new();
            public Vector2 at;
            public float sown;
            public SpriteRenderer ink;
        }
        private sealed class WatchBolt
        {
            public Resident shooter, victim;
            public Vector2 start,end;
            public float fired,duration;
            public SpriteRenderer ink;
        }
        readonly List<MarkPrint> hearthPrints=new();
        readonly Stack<MarkPrint> restingPrints=new();
        readonly List<WatchSnare> watchSnares=new();
        readonly List<DustCircle> dustCircles=new();
        readonly List<WatchBolt> watchBolts=new();
        const float SnareSeconds=7, BoltSeconds=4;

        void ClearHearthEffects()
        {
            foreach (var s in watchSnares) Destroy(s.ink.gameObject);
            foreach (var d in dustCircles) Destroy(d.ink.gameObject);
            foreach (var b in watchBolts) Destroy(b.ink.gameObject);
            watchSnares.Clear(); dustCircles.Clear(); watchBolts.Clear();
            while (hearthPrints.Count>0) RecyclePrint(hearthPrints.Count-1);
        }

        void PlaceMark(Resident walker, Resident observer,FordItem kind,float now,float duration)
        {
            var a=Owner(walker);
            if (kind==FordItem.Flour && a.markEnd>now && a.markKind==FordItem.WispSalt) return;
            a.markEnd=now+duration;
            a.markLength=duration;
            a.markKind=kind;
            a.markedBy=observer;
            a.lastStep=walker.at;
            a.leftFoot=false;
            // A spark at the first heel lets the setter see that the salt took immediately.
            WritePrint(walker,walker.at,Vector2.down,kind,now);
        }

        void RecyclePrint(int i)
        {
            var print=hearthPrints[i];
            print.ink.enabled=false; print.walker=null;
            hearthPrints.RemoveAt(i);
            restingPrints.Push(print);
        }
        void WritePrint(Resident p,Vector2 at,Vector2 direction,FordItem kind,float now)
        {
            int count=0,oldest=-1;
            for (int i=0;i<hearthPrints.Count;i++)
                if (hearthPrints[i].walker==p && hearthPrints[i].kind==kind) { if (oldest<0) oldest=i; count++; }
            int cap=kind==FordItem.WispSalt ? 30 : PrintsPerResident;
            if (count>=cap) RecyclePrint(oldest);
            else if (hearthPrints.Count>=PrintCapacity) RecyclePrint(0);
            var a=Owner(p);
            var print=restingPrints.Count>0 ? restingPrints.Pop() : new MarkPrint();
            print.paw=ResidentIsWolf(p);
            var art=print.paw ? pawPad : bootHeel;
            if (!print.ink)
            {
                print.ink=Place("След на земле",art,at,0,false);
                SetPrintEmission(print.ink);
            }
            else { SetDrawing(print.ink,art); SetPrintEmission(print.ink); }
            print.ink.enabled=true;
            print.walker=p;
            print.at=at+new Vector2(-direction.y,direction.x)*(a.leftFoot ? -2 : 2);
            print.direction=direction; print.born=now; print.rightBoot=a.leftFoot; print.kind=kind;
            a.leftFoot=!a.leftFoot;
            hearthPrints.Add(print);
        }
        static void SetPrintEmission(SpriteRenderer ink)
        {
            // Rune ink keeps its own green light in the nightly weather wash.
            ink.sharedMaterial.SetFloat("_FordSurface",4);
        }
        void AdvancePrints(float now)
        {
            bool scent=MoonIsUp && !vampireNight && (carriesWolfMark || rivalTraveller!=null || watchHunter!=null || otherPose.marked);
            foreach (var p in residents)
            {
                var a=Owner(p);
                if (scent && !a.lost && !IsMarkedMonster(p) && !IsBatFlying(p)) AdvanceScent(p,a,now);
                else a.trailStarted=false;
                if (a.markEnd<=now || a.lost) continue;
                var delta=p.at-a.lastStep;
                if (delta.sqrMagnitude>100*100) { a.lastStep=p.at; continue; }
                float distance=delta.magnitude;
                if (distance<MarkStep) continue;
                var aim=delta/distance;
                int steps=Mathf.FloorToInt(distance/MarkStep);
                for(int j=0;j<steps;j++) { a.lastStep+=aim*MarkStep; WritePrint(p,a.lastStep,aim,a.markKind,now); }
            }
            for (int i=hearthPrints.Count-1;i>=0;i--)
            {
                var print=hearthPrints[i];
                float age=now-print.born;
                if (age>TrackLife(print.kind)) { RecyclePrint(i); continue; }
                print.ink.enabled=print.kind!=FordItem.None || CanSeeScent(localResident);
                if (!print.ink.enabled) continue;
                var shape=print.paw ? (age<.10f ? pawPad : pawPrint) : (age<.10f ? bootHeel : bootPrint);
                if (print.ink.sprite!=shape) { SetDrawing(print.ink,shape); SetPrintEmission(print.ink); }
                PoseFootprint(print);
                print.ink.flipX=print.rightBoot;
                print.ink.color=TrackTint(print.kind,age);
            }
        }

        private bool CanSeeScent(Resident observer) => observer!=null && MoonIsUp && !vampireNight &&
            (observer==localResident ? wolfForm && !ChangingShape :
                observer==secondTraveller ? otherPose.wolf && otherPose.morph>=1 :
                observer==watchHunter ? hunterIsWolf :
                netPoses.TryGetValue(observer,out var pose) && pose.wolf && pose.morph>=1);

        private void AdvanceScent(Resident walker,PocketOwner owner,float now)
        {
            Vector2 delta=walker.at-owner.trailStep;
            if (!owner.trailStarted || delta.sqrMagnitude>100*100)
            {
                owner.trailStarted=true;
                owner.trailStep=walker.at;
                return;
            }
            const float stride=10;
            float distance=delta.magnitude;
            if (distance<stride) return;
            Vector2 direction=delta/distance;
            for (int i=0;i<(int)(distance/stride);i++)
            {
                owner.trailStep+=direction*stride;
                WritePrint(walker,owner.trailStep,direction,FordItem.None,now);
            }
        }

        private static float TrackLife(FordItem kind) => kind==FordItem.WispSalt ? SaltPrintLife : kind==FordItem.None ? 4.2f : PrintLife;

        private static Color TrackTint(FordItem kind,float age)
        {
            var tint=kind==FordItem.WispSalt ? new Color(.91f,1,.90f) :
                kind==FordItem.None ? new Color(.79f,.69f,.93f) : new Color(.96f,.83f,.63f);
            tint.a=(1-Mathf.SmoothStep(0,1,Mathf.InverseLerp(1,TrackLife(kind),age)))*(kind==FordItem.WispSalt ? .95f : .73f);
            return tint;
        }

        private void PoseFootprint(MarkPrint print)
        {
            int depth=ViewDepth(print.at,-2);
            float angle=Mathf.Atan2(-print.direction.y,print.direction.x)*Mathf.Rad2Deg-90;
            print.ink.transform.SetLocalPositionAndRotation(World(print.at)+DepthOffset(depth),Quaternion.Euler(0,0,angle));
            print.ink.sortingOrder=depth;
        }

        private void PoseFlyingBolt(WatchBolt bolt, float t)
        {
            var at=Vector2.Lerp(bolt.start,bolt.end,t);
            PoseFigure(bolt.ink,at,12+Mathf.Sin(Mathf.Clamp01(t)*Mathf.PI)*2,1);
            var dir=ToScreen(bolt.end-bolt.start);
            bolt.ink.transform.localRotation=upright*Quaternion.Euler(0,0,Mathf.Atan2(-dir.y,dir.x)*Mathf.Rad2Deg);
        }

        void LayWatchSnare(Vector2 at, Resident owner,float now)
        {
            var ink=Place("Верёвочная петля",trapSet,at,0,false);
            watchSnares.Add(new WatchSnare {at=at,setter=owner,laid=now,ink=ink});
        }
        void SprinkleFlour(Vector2 at, Resident owner,float now)
        {
            var dust=new DustCircle { sower=owner,at=at,sown=now,ink=Place("Мука на дороге",chalkDust,at,0,false) };
            dust.ink.transform.localScale=Vector3.one*1.5f;
            dustCircles.Add(dust);
        }
        void ShootBolt(Resident shooter,Resident victim,float now)
        {
            Vector2 dir=(victim.at-shooter.at).normalized;
            var bolt=new WatchBolt {shooter=shooter,victim=victim,start=shooter.at+dir*7,
                end=victim.at,fired=now,ink=Place("Тупой болт",flightBolt,shooter.at,0,false)};
            bolt.duration=Mathf.Max(.06f,Vector2.Distance(bolt.start,bolt.end)/300);
            watchBolts.Add(bolt);
            PlayCombat(CombatCue.Crossbow, shooter.at);
            if (NetAuthority)
                foreach (var seat in netSeats)
                {
                    Vector2? eye = NetViewpoint(seat.Value);
                    if (NetInRange(eye,bolt.start) && NetInRange(eye,bolt.end)) netUrgent.Add(seat.Key);
                }
        }
        void Restrain(Resident person,Resident setter,FordItem cause,float now,float duration)
        {
            if (!ResidentCanAct(person)) return;
            var a=Owner(person);
            a.snareEnd=now+duration; a.snareLength=duration; a.restraint=cause;
            a.bag.Stow();
            if (ResidentIsWolf(person) && !ResidentIsWolf(setter)) a.repels++;
        }
        void UpdateItemEffects(float now)
        {
            for (int i=watchSnares.Count-1;i>=0;i--)
            {
                var snare=watchSnares[i];
                if (snare.sprung>=0 && now-snare.sprung>3 || now-snare.laid>85)
                {
                    if (snare.sprung<0) SpawnItem(FordItem.Snare,1,snare.at);
                    Destroy(snare.ink.gameObject); watchSnares.RemoveAt(i); continue;
                }
                if ((snare.at-snare.setter.at).sqrMagnitude>17*17) snare.setterLeft=true;
                if (snare.sprung>=0 && now-snare.sprung>.12f && snare.ink.sprite!=trapShut) SetDrawing(snare.ink,trapShut);
                if (snare.sprung<0 && now-snare.laid>.8f)
                    foreach (var resident in residents)
                    {
                        if (resident==snare.setter && !snare.setterLeft || !ResidentCanAct(resident) ||
                            (snare.at-resident.at).sqrMagnitude>10*10 || !OpenSegment(snare.at,resident.at)) continue;
                        Restrain(resident,snare.setter,FordItem.Snare,now,SnareSeconds);
                        snare.sprung=now;
                        SetDrawing(snare.ink,trapClosing);
                        break;
                    }
                PoseFigure(snare.ink,snare.at,0,-2);
                snare.ink.color=new Color(1,1,1,snare.sprung<0 ? 1 : 1-Ramp(1.5f,3,now-snare.sprung));
            }
            for (int i=dustCircles.Count-1;i>=0;i--)
            {
                var dust=dustCircles[i];
                if (now-dust.sown>28)
                { Destroy(dust.ink.gameObject); dustCircles.RemoveAt(i); continue; }
                foreach (var p in residents)
                    if(p!=dust.sower && ResidentCanAct(p) && !dust.touched.Contains(p) &&
                        (p.at-dust.at).sqrMagnitude<16*16 && OpenSegment(dust.at,p.at))
                    {
                        dust.touched.Add(p);
                        PlaceMark(p,dust.sower,FordItem.Flour,now,10);
                    }
                PoseFigure(dust.ink,dust.at,0,-3);
                dust.ink.color=new Color(1,1,1,.78f*(1-Ramp(18,28,now-dust.sown)));
            }
            for (int i=watchBolts.Count-1;i>=0;i--)
            {
                var bolt=watchBolts[i];
                float t=(now-bolt.fired)/bolt.duration;
                PoseFlyingBolt(bolt,t);
                if (t<1) continue;
                if ((bolt.victim.at-bolt.end).sqrMagnitude<=13*13 && OpenSegment(bolt.start,bolt.victim.at))
                    Restrain(bolt.victim,bolt.shooter,FordItem.Crossbow,now,BoltSeconds);
                Destroy(bolt.ink.gameObject); watchBolts.RemoveAt(i);
            }
            AdvancePrints(now);
        }

        int SatchelStatusCount
        {
            get {
                if (!satchelReady) return 0;
                int count=0;
                CollectItemStatus(-1,ref count,out _,out _,out _,out _);
                return count;
            }
        }
        void SatchelStatus(int index,out string label,out float remaining,out float duration,out FordItem icon)
        {
            int n=0;
            CollectItemStatus(index,ref n,out label,out remaining,out duration,out icon);
        }
        void CollectItemStatus(int wanted,ref int count,out string label,out float remaining,out float duration,out FordItem icon)
        {
            int n=count;
            string caption=null; float left=0,span=0; FordItem art=FordItem.None;
            float now=Time.timeSinceLevelLoad;
            void Status(string title,float end,float length,FordItem item)
            {
                if (end<=now) return;
                if (n++!=wanted) return;
                caption=title; left=end-now; span=length; art=item;
            }
            if (satchelReady)
            {
                var me=Owner(localResident);
                Status("Сытный шаг",me.fedEnd,BreadSeconds,FordItem.Bread);
                Status("Слепит солнечный прах",me.dazzledUntil,SunSlowSeconds,FordItem.SunPowder);
                Status(me.restraint==FordItem.Crossbow ? "Оглушение" : "В силке",me.snareEnd,me.snareLength,me.restraint);
                foreach (var p in residents)
                {
                    var who=Owner(p);
                    if (p!=localResident && who.markedBy!=localResident) continue;
                    if (who.markEnd<=now) continue;
                    Status(p==localResident ? "Ваш след виден" : "След · "+TradespersonName(p),who.markEnd,who.markLength,who.markKind);
                }
                if (me.wounded)
                {
                    float toDay=Mathf.Repeat(WatchDawn-timeOfDay,1)*CycleSeconds;
                    Status(me.patrolBleeding ? "Кровотечение" : "До рассвета",now+toDay,CycleSeconds,FordItem.Bandage);
                }
            }
            count=n; label=caption; remaining=left; duration=span; icon=art;
        }
    }
}
