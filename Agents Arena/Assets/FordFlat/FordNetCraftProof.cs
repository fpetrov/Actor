using System;
using System.IO;
using System.Linq;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private bool craftProofFlags, craftFixture, craftProved, craftEntered, craftSawHelp, craftClosedHelp;
        private int craftProvedCount, proofCraftOrder;
        private float craftProofStart, craftProofNext, craftProofTrace;
        private string craftReceipt;
        private readonly bool[] proofJobs = new bool[6];

        private void ReadCraftProofFlags()
        {
            craftProofFlags=true;
            var args=Environment.GetCommandLineArgs();
            int i=Array.IndexOf(args,"--ford-craft-proof");
            if (i>=0 && i+1<args.Length) craftReceipt=Path.GetFullPath(args[i+1]);
            craftFixture=Array.IndexOf(args,"--ford-craft-fixture")>=0;
        }
        // This setup is available only as an operator flag on a separate verification worker.
        // No game packet can enable the fixture or choose coordinates.
        private void PrepareCraftProofDoors()
        {
            if (!craftProofFlags) ReadCraftProofFlags();
            if (!craftFixture || net.Peers.Length<2) return;
            foreach (var peer in net.Peers)
            {
                WithNetPeer(peer,()=> {
                    FindWorksite(craftTime);
                    if(workTarget!=null) feet=workTarget.door;
                });
            }
        }
        private void VerifyCraftFromClient()
        {
            if (!craftProofFlags) ReadCraftProofFlags();
            if(craftReceipt==null || craftProved || net.Peers.Length<2 || !NetGuest) return;
            float now=Time.realtimeSinceStartup;
            if (craftProofStart==0) craftProofStart=now;
            if (now-craftProofStart>180) { FinishCraftProof(false,"timeout at trade "+profession+" step "+work.stage); return; }
            bool baker=net.LocalPeer!=net.OwnerPeer;
            if (baker && craftProvedCount>=1 || craftProvedCount==6)
            {
                if (Enumerable.Range(0,6).All(trade=>worksites.Any(site=>site.trade==trade && site.orders>0)) && bridgeMended) FinishCraftProof(true,"all professions completed and bridge open on both clients");
                return;
            }
            if (now<craftProofNext) return;
            craftProofNext=now+.10f;
            int wanted=baker?1:craftProvedCount;
            if (profession!=wanted)
            {
                NetSendCommand(NetTrade);
                craftProofNext=now+Mathf.Max(.4f,net.RttMs*.001f+.25f);
                return;
            }
            FindWorksite(craftTime);
            if (workTarget==null) return;
            int totalOrders=worksites.Where(site=>site.trade==wanted).Sum(site=>site.orders);
            if (now>=craftProofTrace)
            {
                craftProofTrace=now+4;
                Debug.Log($"FORD_CRAFT_PROGRESS peer={net.LocalPeer} trade={profession} puzzle={CraftOpen} near={CraftNear} stage={work.stage} choice={work.choice} herbs={string.Join(",",work.herbIn)}/{string.Join(",",work.herbWanted)} help={work.workHelp} oil={work.measure:F2}/{work.oilMark:F2} water={work.grist:F2} orders={totalOrders}");
            }
            if (!CraftOpen)
            {
                if (craftEntered && totalOrders>proofCraftOrder)
                {
                    proofJobs[wanted]=true; craftProvedCount++; craftEntered=false;
                    Debug.Log("FORD_CRAFT_COMPLETED "+wanted+" by "+net.LocalPeer);
                }
                else if (CraftNear)
                {
                    proofCraftOrder=totalOrders;
                    NetSendCommand(CraftCommand,w=>w.Write((byte)WorkMessage.Begin));
                }
                return;
            }
            craftEntered=true;
            if (wanted==0 && !craftClosedHelp)
            {
                if (!craftSawHelp && !work.workHelp || craftSawHelp && work.workHelp)
                {
                    NetSendCommand(CraftCommand,w=>w.Write((byte)WorkMessage.Help));
                    craftProofNext=now+Mathf.Max(.5f,net.RttMs*.001f+.25f);
                }
                if(work.workHelp) craftSawHelp=true;
                else if (craftSawHelp) craftClosedHelp=true;
                return;
            }
            CraftButtons key=0; CraftHeld held=0;
            switch (wanted)
            {
                case 0:
                    if (work.measure<work.oilMark-.06f) held=CraftHeld.Pour;
                    break;
                case 1:
                    int from=work.cut[work.cutCount-1], to=work.pattern[work.cutCount];
                    key=to==from-3?CraftButtons.Up:to==from+3?CraftButtons.Down:to>from?CraftButtons.Right:CraftButtons.Left;
                    break;
                case 2:
                    key=work.herbIn[work.choice]>work.herbWanted[work.choice]?CraftButtons.Undo:
                        work.herbIn[work.choice]<work.herbWanted[work.choice]?CraftButtons.Press:CraftButtons.Right;
                    break;
                case 3:
                    float error=MillStreamAt(work.workAge+.16f)-work.millGate;
                    held=error>.042f?CraftHeld.Right:error<-.042f?CraftHeld.Left:0;
                    break;
                case 4:
                    if (work.workAge-work.replayFrom<work.cutLength*.58f+.25f) return;
                    key=work.pattern[work.stage]==0?CraftButtons.Left:work.pattern[work.stage]==2?CraftButtons.Right:CraftButtons.Down;
                    break;
                case 5:
                    key=work.choice==work.pattern[work.stage]?CraftButtons.Press:CraftButtons.Right;
                    break;
            }
            if (key!=0 || held!=netLastHeld)
            {
                SendToolKeys(key,held);
                if (key!=0) craftProofNext=now+Mathf.Max(.35f,net.RttMs*.001f+.25f);
            }
        }
        [Serializable] private sealed class WorkshopReceipt
        {
            public bool passed, bridge;
            public string result;
            public int peer;
            public bool[] solved;
            public int[] orders;
        }
        private void FinishCraftProof(bool pass,string msg)
        {
            craftProved=true;
            File.WriteAllText(craftReceipt,JsonUtility.ToJson(new WorkshopReceipt{passed=pass,bridge=bridgeMended,
                peer=net.LocalPeer,result=msg,solved=proofJobs,orders=worksites.Select(s=>s.orders).ToArray()},true));
            Debug.Log("FORD_CRAFT_PROOF "+pass+" "+msg);
        }
    }
}
