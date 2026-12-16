using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private readonly List<int> netVisibleRows=new();
        private Predicate<int> privatePrint;
        private List<int> NetRowsInView<T>(List<T> entries,Vector2? observer,Func<T,Vector2> at,Func<T,Vector2> end=null)
        {
            netVisibleRows.Clear();
            for(int i=0;i<entries.Count;i++)
            {
                var entry=entries[i];
                if(NetInRange(observer,at(entry)) && (end==null || NetInRange(observer,end(entry)))) netVisibleRows.Add(i);
            }
            return netVisibleRows;
        }
        private void NetWriteGround(BinaryWriter w,float t,Vector2? viewpoint, Resident recipient=null)
        {
            var rows=NetRowsInView(looseItems,viewpoint,item=>item.at);
            w.Write((ushort)rows.Count);
            foreach(int i in rows) { var item=looseItems[i]; w.Write((byte)item.kind); w.Write(item.count); NetPoint(w,item.at); }
            rows=NetRowsInView(watchSnares,viewpoint,s=>s.at); w.Write((ushort)rows.Count);
            foreach(int i in rows) { var s=watchSnares[i]; NetPoint(w,s.at); w.Write(s.sprung<0?-1:t-s.sprung); }
            rows=NetRowsInView(dustCircles,viewpoint,d=>d.at); w.Write((ushort)rows.Count);
            foreach(int i in rows) { var d=dustCircles[i]; NetPoint(w,d.at); w.Write(t-d.sown); }
            rows=NetRowsInView(watchBolts,viewpoint,b=>b.start,b=>b.end); w.Write((ushort)rows.Count);
            foreach(int i in rows) { var b=watchBolts[i]; NetPoint(w,b.start); NetPoint(w,b.end); w.Write(t-b.fired); w.Write(b.duration); }
            rows=NetRowsInView(hearthPrints,viewpoint,f=>f.at);
            if (!CanSeeScent(recipient)) rows.RemoveAll(privatePrint ??= i => hearthPrints[i].kind == FordItem.None);
            w.Write((byte)rows.Count);
            foreach(int i in rows)
            { var f=hearthPrints[i]; NetPoint(w,f.at); NetPoint(w,f.direction); w.Write(f.paw); w.Write(f.rightBoot); w.Write((byte)f.kind); w.Write(t-f.born); }
        }
        private readonly List<(Vector2 Start,Vector2 End,float Fired)> previousBolts=new();
        private void NetReadGround(BinaryReader r,float t,bool initial)
        {
            int count=r.ReadUInt16();
            for(int i=0;i<count;i++)
            {
                var kind=(FordItem)r.ReadByte(); int amount=r.ReadInt32(); var point=NetPoint(r);
                if(i==looseItems.Count)
                {
                    var ink=Place(ItemName(kind),pocketIcons[kind],point,0,false);
                    ink.transform.localScale=Vector3.one*.77f; looseItems.Add(new LooseItem{ink=ink});
                }
                var item=looseItems[i]; if(item.kind!=kind) SetDrawing(item.ink,pocketIcons[kind]);
                item.kind=kind; item.count=amount; item.at=point;
            }
            while(looseItems.Count>count) { var last=looseItems[looseItems.Count-1]; Destroy(last.ink.gameObject); looseItems.RemoveAt(looseItems.Count-1); }
            count=r.ReadUInt16();
            for(int i=0;i<count;i++)
            {
                var at=NetPoint(r); float age=r.ReadSingle();
                if(i==watchSnares.Count) watchSnares.Add(new WatchSnare{ink=Place("Верёвочная петля",trapSet,at,0,false)});
                var s=watchSnares[i]; s.at=at; s.sprung=age<0?-1:t-age;
                SetDrawing(s.ink,age<0?trapSet:age<.12f?trapClosing:trapShut);
            }
            while(watchSnares.Count>count) { int i=watchSnares.Count-1; Destroy(watchSnares[i].ink.gameObject); watchSnares.RemoveAt(i); }
            count=r.ReadUInt16();
            for(int i=0;i<count;i++)
            {
                var at=NetPoint(r); float age=r.ReadSingle();
                if(i==dustCircles.Count) SprinkleFlour(at,null,t-age);
                dustCircles[i].at=at; dustCircles[i].sown=t-age;
            }
            while(dustCircles.Count>count) { int i=dustCircles.Count-1; Destroy(dustCircles[i].ink.gameObject); dustCircles.RemoveAt(i); }
            previousBolts.Clear();
            foreach (var bolt in watchBolts) previousBolts.Add((bolt.start,bolt.end,bolt.fired));
            count=r.ReadUInt16();
            for(int i=0;i<count;i++)
            {
                var start=NetPoint(r); var end=NetPoint(r); float age=r.ReadSingle(), duration=r.ReadSingle();
                if (!initial && age>=0 && age<.25f &&
                    !previousBolts.Exists(b=>b.Start==start && b.End==end && Mathf.Abs(b.Fired-(t-age))<.22f))
                    PlayCombat(CombatCue.Crossbow,start);
                if(i==watchBolts.Count) watchBolts.Add(new WatchBolt{ink=Place("Тупой болт",flightBolt,start,0,false)});
                var b=watchBolts[i]; b.start=start; b.end=end; b.fired=t-age; b.duration=duration;
            }
            while(watchBolts.Count>count) { int i=watchBolts.Count-1; Destroy(watchBolts[i].ink.gameObject); watchBolts.RemoveAt(i); }
            count=r.ReadByte();
            for(int i=0;i<count;i++)
            {
                var at=NetPoint(r); var dir=NetPoint(r); bool paw=r.ReadBoolean(), right=r.ReadBoolean();
                var kind=(FordItem)r.ReadByte(); float age=r.ReadSingle();
                if(i==hearthPrints.Count)
                {
                    var f=restingPrints.Count>0?restingPrints.Pop():new MarkPrint {ink=Place("След",bootHeel,at,0,false)};
                    f.ink.enabled=true; hearthPrints.Add(f);
                }
                var print=hearthPrints[i]; print.at=at; print.direction=dir; print.paw=paw;
                print.born=t-age; print.kind=kind; print.rightBoot=right;
                SetDrawing(print.ink,paw?(age<.1f?pawPad:pawPrint):(age<.1f?bootHeel:bootPrint));
                SetPrintEmission(print.ink);
            }
            while(hearthPrints.Count>count) RecyclePrint(hearthPrints.Count-1);
        }
        private void NetPoseItems(float t)
        {
            foreach(var item in looseItems) PoseFigure(item.ink,item.at,4+.5f*Mathf.Sin(t*2+item.at.x*.1f));
            foreach(var s in watchSnares) PoseFigure(s.ink,s.at,0,-2);
            foreach(var d in dustCircles) { PoseFigure(d.ink,d.at,0,-3); d.ink.color=new Color(1,1,1,.78f*(1-Ramp(18,28,t-d.sown))); }
            foreach(var b in watchBolts) PoseFlyingBolt(b,(t-b.fired)/b.duration);
            foreach(var f in hearthPrints)
            {
                PoseFootprint(f); f.ink.flipX=f.rightBoot;
                f.ink.color=TrackTint(f.kind,t-f.born);
            }
        }

        private sealed class NetAnimal
        {
            internal Animal animal;
            internal Vector2 from,to;
            internal float stamp;
            internal int seen;
        }
        private readonly Dictionary<int,NetAnimal> netAnimals=new();
        private readonly List<int> netExpiredAnimals=new();
        private static readonly string[] NetSpecies={"Hare","Robin","Tit","Magpie","Glowworm"};
        private bool netFaunaInitialized;
        private int netAnimalOrigin;
        private void NetUpdateAnimals(float t,float dt)
        {
            var oldFeet=feet; var oldFocus=cameraFocus;
            if(net.Peers.Length>0)
            {
                int peer=net.Peers[netAnimalOrigin%net.Peers.Length];
                if(netSeats.TryGetValue(peer,out var origin)) feet=cameraFocus=origin.at;
                if(t>=nextWildSpawn) netAnimalOrigin=(netAnimalOrigin+1)%net.Peers.Length;
            }
            UpdateWildlife(t,dt); feet=oldFeet; cameraFocus=oldFocus;
        }
        private bool NetFrightened(Vector2 at,float distance)
        {
            foreach(var pair in netSeats) if(!ResidentFallen(pair.Value) && (at-pair.Value.at).sqrMagnitude<distance*distance) return true;
            return false;
        }
        private void NetWriteFauna(BinaryWriter w,Vector2? viewpoint)
        {
            var rows=NetRowsInView(fauna,viewpoint,a=>a.at); w.Write((byte)rows.Count);
            foreach(int i in rows)
            {
                var a=fauna[i];
                w.Write(a.networkId); w.Write((byte)a.drawingKind);
                NetPoint(w,a.at); w.Write(a.lift); w.Write((byte)Mathf.Clamp(Mathf.RoundToInt(a.fade*255),0,255)); w.Write(a.ink.flipX);
                w.Write((byte)(a.currentPose==a.travel?1:a.currentPose!=null && a.currentPose==a.hop?2:a.currentPose!=null && a.currentPose==a.gather?3:0));
                w.Write(a.poseTime);
            }
        }
        private void NetReadFauna(BinaryReader r)
        {
            if(!netFaunaInitialized)
            {
                foreach(var a in fauna) Destroy(a.ink.gameObject);
                fauna.Clear(); netFaunaInitialized=true;
            }
            float time=Time.timeSinceLevelLoad;
            int count=r.ReadByte();
            for(int i=0;i<count;i++)
            {
                int key=r.ReadInt32(), kind=r.ReadByte(); Vector2 at=NetPoint(r); float lift=r.ReadSingle(), fade=r.ReadByte()/255f;
                bool flip=r.ReadBoolean(); int pose=r.ReadByte(); float poseAt=r.ReadSingle();
                if(kind>=NetSpecies.Length) continue;
                if(!netAnimals.TryGetValue(key,out var track))
                {
                    var species=kind==0?Species.Hare:kind==4?Species.Firefly:Species.Bird;
                    var art=library[NetSpecies[kind]];
                    var idle=art.Find(species==Species.Hare?"Listen":species==Species.Bird?"Perch":"Drift");
                    var animal=new Animal{species=species,at=at,idle=idle,travel=art.Find(species==Species.Hare?"Bound":species==Species.Bird?"Flight":"Drift"),
                        hop=art.Find("Hop"),gather=art.Find("Gather"),ink=Place(NetSpecies[kind],idle.frames[0],at,0,false)};
                    track=new NetAnimal{animal=animal}; netAnimals.Add(key,track); fauna.Add(animal);
                }
                var a=track.animal; track.from=a.at; track.to=at; track.stamp=time; track.seen=netSnapshotSequence;
                a.lift=lift; a.fade=fade; a.ink.flipX=flip; a.currentPose=(pose==1?a.travel:pose==2?a.hop:pose==3?a.gather:a.idle)??a.idle; a.poseTime=poseAt;
            }
            netExpiredAnimals.Clear();
            foreach(var pair in netAnimals) if(pair.Value.seen!=netSnapshotSequence) netExpiredAnimals.Add(pair.Key);
            foreach(int key in netExpiredAnimals)
            {
                var a=netAnimals[key].animal; Destroy(a.ink.gameObject); fauna.Remove(a); netAnimals.Remove(key);
            }
        }
        private void NetDrawAnimals(float time,float dt)
        {
            foreach(var data in netAnimals.Values)
            {
                var a=data.animal; float turn=Mathf.Clamp01((time-data.stamp)*8);
                a.at=Vector2.Lerp(data.from,data.to,turn); if(!CouncilActive) a.poseTime+=dt;
                SetDrawing(a.ink,a.currentPose.At(a.poseTime)); a.ink.color=new Color(1,1,1,a.fade);
                PoseFigure(a.ink,a.at,a.lift,a.species==Species.Bird && a.lift>10?160:0);
            }
        }
    }
}
