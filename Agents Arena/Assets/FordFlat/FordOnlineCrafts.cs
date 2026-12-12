using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const byte CraftCommand = 40;
        private enum WorkMessage : byte { Begin, Controls, Close, Help }
        private sealed class Worker
        {
            public readonly WorkProgress progress = new();
            public CraftHeld held;
        }
        private readonly Dictionary<int,Worker> netWorkers = new();
        private CraftHeld netLastHeld;
        private bool netHadBench;
        private int netAudibleNote = -1;

        private bool NetCrafting(int peer) => netWorkers.TryGetValue(peer,out var worker) && worker.progress.bench!=null;
        private void NetReleaseBench(int peer)
        {
            if (NetAuthority) netWorkers.Remove(peer);
        }

        private void NetResetCraft()
        {
            netWorkers.Clear();
            work=new WorkProgress();
            netHadBench=false;
            netLastHeld=0;
            netAudibleNote=-1;
            CraftConsumesInput=false;
        }

        // Each authenticated player has a separate puzzle. Only the room awards its shared result.
        private void AtNetBench(int peer, Worker worker, Action task)
        {
            WithNetPeer(peer, () => {
                var previous=work;
                var target=workTarget;
                try { work=worker.progress; task(); }
                finally { work=previous; workTarget=target; }
            });
        }

        private void NetCraftCommand(int peer,BinaryReader reader)
        {
            var kind=(WorkMessage)reader.ReadByte();
            if (kind==WorkMessage.Begin)
            {
                if (!NetMayAct(peer) || CouncilActive || WatchFinished || NetCrafting(peer)) return;
                if (!netWorkers.TryGetValue(peer,out var worker)) netWorkers[peer]=worker=new Worker();
                AtNetBench(peer,worker,() => {
                    FindWorksite(craftTime);
                    if (!CraftNear || !ResidentCanAct(localResident)) return;
                    foreach (var occupant in netWorkers.Values)
                        if (occupant.progress.bench==workTarget) return;
                    worker.held=0;
                    BeginWork(workTarget);
                });
                return;
            }
            if (!netWorkers.TryGetValue(peer,out var owner) || owner.progress.bench==null) return;
            if (kind==WorkMessage.Close) { owner.progress.bench=null; owner.held=0; return; }
            if (CouncilActive || WatchFinished || !NetMayAct(peer)) return;
            if (kind==WorkMessage.Help) { owner.progress.workHelp=!owner.progress.workHelp; owner.held=0; return; }
            if (kind!=WorkMessage.Controls) return;
            var pressed=(CraftButtons)reader.ReadByte();
            var held=(CraftHeld)reader.ReadByte();
            if ((byte)pressed>127 || (byte)held>7) return;
            owner.held=held;
            AtNetBench(peer,owner,() => StepWork(0,pressed,held));
        }

        private void NetCraftFrame(float time,float dt,bool allowInput)
        {
            craftTime=time;
            if (NetAuthority)
            {
                PrepareCraftProofDoors();
                foreach (var pair in netWorkers)
                {
                    var worker=pair.Value;
                    var site=worker.progress.bench;
                    if (site==null) continue;
                    if (CouncilActive || WatchFinished || !NetMayAct(pair.Key)) { worker.progress.bench=null; continue; }
                    AtNetBench(pair.Key,worker,() => {
                        if (wolfForm || ChangingShape || !ResidentCanAct(localResident) || (feet-site.door).sqrMagnitude>32*32)
                            worker.progress.bench=null;
                        else StepWork(Mathf.Min(dt,.1f),0,worker.held);
                    });
                }
                return;
            }

            FindWorksite(time);
            DrawBelfry(time);
            CraftConsumesInput=CraftOpen;
            AdvanceWorkDisplay(dt);
            VerifyCraftFromClient();
            if (craftReceipt!=null || vigilControl) return;
            var keys=Keyboard.current;
            if (!CraftOpen)
            {
                netHadBench=false; netLastHeld=0; netAudibleNote=-1;
                if (allowInput && !OnlineMenuOpen && !CouncilActive && CraftNear && keys?.gKey.wasPressedThisFrame==true)
                    NetSendCommand(CraftCommand,w=>w.Write((byte)WorkMessage.Begin));
                return;
            }
            if (!netHadBench) { netHadBench=true; netLastHeld=0; }
            if (CouncilActive || keys==null || OnlineMenuOpen || !Application.isFocused && !Application.isBatchMode)
            {
                if (netLastHeld!=0) SendToolKeys(0,0);
                return;
            }
            int button=Mouse.current?.leftButton.wasPressedThisFrame==true ? WorkPanelButton() : 0;
            if (keys.escapeKey.wasPressedThisFrame || button==2)
            { NetSendCommand(CraftCommand,w=>w.Write((byte)WorkMessage.Close)); return; }
            if (keys.hKey.wasPressedThisFrame || button==1)
            { NetSendCommand(CraftCommand,w=>w.Write((byte)WorkMessage.Help)); return; }
            var held=ReadCraftHeld(keys);
            var pressed=ReadCraftButtons(keys);
            if (pressed!=0 || held!=netLastHeld) SendToolKeys(pressed,held);
            if (!work.workHelp && work.bench.trade==4)
            {
                int note=ListeningNote;
                if (note>=0 && note!=netAudibleNote) PlayChime(work.pattern[note]);
                netAudibleNote=note;
            }
        }

        // Extrapolate only what is drawn between server samples. Puzzle completion and rewards
        // remain on the authority, including oil release and the sluice's time inside its band.
        private void AdvanceWorkDisplay(float dt)
        {
            if (work.bench==null || work.workHelp) return;
            work.workAge+=Mathf.Clamp(dt,0,.1f);
            if (work.bench.trade==0 && (netLastHeld & CraftHeld.Pour)!=0)
                work.measure=Mathf.Clamp01(work.measure+Mathf.Min(dt,.1f)*(.39f+.06f*Mathf.Sin(work.workAge*2)));
            if (work.bench.trade==3)
                AdvanceSluice(((netLastHeld & CraftHeld.Right)!=0?1:0)-((netLastHeld & CraftHeld.Left)!=0?1:0),work.workAge);
        }

        private void SendToolKeys(CraftButtons edges,CraftHeld held)
        {
            netLastHeld=held;
            NetSendCommand(CraftCommand,w=>{ w.Write((byte)WorkMessage.Controls); w.Write((byte)edges); w.Write((byte)held); });
        }

        private void NetWriteCraftState(int peer,BinaryWriter w)
        {
            w.Write(bridgeMended);
            w.Write(Math.Max(0,bellUntil-craftTime));
            foreach (var site in worksites)
            {
                w.Write(site.orders); w.Write((byte)site.flour); w.Write(Math.Max(0,site.ready-craftTime));
            }
            netWorkers.TryGetValue(peer,out var worker);
            var p=worker?.progress;
            w.Write(p?.workNotice ?? "");
            w.Write(Math.Max(0,(p?.noticeUntil??0)-craftTime));
            int siteIndex=p?.bench==null ? -1 : worksites.IndexOf(p.bench);
            w.Write((short)siteIndex);
            if (siteIndex<0) return;
            w.Write(p.workAge); w.Write(p.measure); w.Write(p.oilMark); w.Write(p.millGate); w.Write(p.grist);
            w.Write(p.replayFrom); w.Write(p.millSeed); w.Write(p.millHandle); w.Write(p.millTick);
            w.Write((byte)p.stage); w.Write((byte)p.choice); w.Write((byte)p.cutCount); w.Write((byte)p.cutLength);
            w.Write(p.hintUntil); w.Write(p.struckAt); w.Write((byte)p.lastBell);
            w.Write(p.pouring); w.Write(p.timberBow); w.Write(p.workHelp); w.Write(p.workHint??"");
            WriteCuts(w,p.pattern); WriteCuts(w,p.cut); WriteCuts(w,p.herbWanted); WriteCuts(w,p.herbIn); WriteCuts(w,p.mortise);
        }

        private static void WriteCuts(BinaryWriter w,int[] values) { foreach(int value in values) w.Write((byte)value); }
        private static void ReadCuts(BinaryReader r,int[] values) { for(int i=0;i<values.Length;i++) values[i]=r.ReadByte(); }

        private void NetReadCraftState(BinaryReader r)
        {
            float t=craftTime=Time.timeSinceLevelLoad;
            bool repaired=r.ReadBoolean();
            if (bridgeMended!=repaired)
            {
                bridgeMended=repaired;
                foreach(var cell in bridgeTrail) trail[cell.index]=repaired ? cell.passage : (byte)0;
                SetDrawing(bridgeArt,library["RepairBridge"].Find(repaired?"Repaired":"Broken").frames[0]);
            }
            float bell=r.ReadSingle(); bellUntil=bell>0 ? t+bell : 0;
            foreach (var site in worksites)
            {
                site.orders=r.ReadInt32(); site.flour=r.ReadByte(); float left=r.ReadSingle(); site.ready=left>0?t+left:0;
            }
            work.workNotice=r.ReadString(); work.noticeUntil=t+r.ReadSingle();
            int siteIndex=r.ReadInt16();
            if (siteIndex < -1 || siteIndex>=worksites.Count) throw new InvalidDataException("Unknown workshop");
            work.bench=siteIndex<0?null:worksites[siteIndex];
            if (work.bench==null) return;
            work.workAge=r.ReadSingle(); work.measure=r.ReadSingle(); work.oilMark=r.ReadSingle();
            work.millGate=r.ReadSingle(); work.grist=r.ReadSingle(); work.replayFrom=r.ReadSingle();
            work.millSeed=r.ReadSingle(); work.millHandle=r.ReadSingle(); work.millTick=r.ReadInt32();
            work.stage=r.ReadByte(); work.choice=r.ReadByte(); work.cutCount=r.ReadByte(); work.cutLength=r.ReadByte();
            work.hintUntil=r.ReadSingle(); work.struckAt=r.ReadSingle(); work.lastBell=r.ReadByte();
            work.pouring=r.ReadBoolean(); work.timberBow=r.ReadBoolean(); work.workHelp=r.ReadBoolean(); work.workHint=r.ReadString();
            ReadCuts(r,work.pattern); ReadCuts(r,work.cut); ReadCuts(r,work.herbWanted); ReadCuts(r,work.herbIn); ReadCuts(r,work.mortise);
            AdvanceWorkDisplay(Mathf.Min(.1f,net.RttMs*.0005f));
        }
    }
}
