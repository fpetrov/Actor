#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Exercises the production game methods and renderers in a disposable Play Mode scene.
        public void VerifySatchelScenarios(Action<string> report)
        {
            if (!Application.isPlaying || !Application.isBatchMode || !satchelReady)
                throw new InvalidOperationException("Run this verification in an isolated Play Mode village.");
            void Check(bool value,string label)
            {
                if (!value) throw new InvalidOperationException("Satchel: "+label);
                report(label);
            }
            var model=new FordSatchel();
            Check(model.Add(FordItem.Bread,9)==9 && model.Count(0)==6 && model.Count(1)==3,"stack splits at six");
            model.Select(1);
            model.Move(1,2);
            Check(model.Active==2 && model.Count(2)==3 && model.Count(1)==0,"selection follows a pocket move");
            model.RemoveAt(0,4);
            model.Move(2,0);
            Check(model.Active==0 && model.Count(0)==5 && model.Count(2)==0,"stack merge follows the held item");
            model.Select(0);
            Check(model.Active==-1,"second press empties hands");
            var fuzz=new System.Random(7419);
            var expected=new int[9];
            model=new FordSatchel();
            for (int i=0;i<1600;i++)
            {
                int slot=fuzz.Next(5), next=fuzz.Next(5);
                var kind=(FordItem)fuzz.Next(1,9); int amount=fuzz.Next(1,16);
                switch (fuzz.Next(5))
                {
                    case 0: expected[(int)kind]+=model.Add(kind,amount); break;
                    case 1: if (model.Take(kind,amount)) expected[(int)kind]-=amount; break;
                    case 2: model.Move(slot,next); break;
                    case 3: var item=model.Item(slot); expected[(int)item]-=model.RemoveAt(slot,amount); break;
                    default: model.Select(slot); break;
                }
                if (model.Active>=0 && model.Equipped==FordItem.None) throw new Exception("Empty active slot");
                for (int j=1;j<9;j++)
                    if (model.Total((FordItem)j)!=expected[j]) throw new Exception("Item conservation");
                for (int j=0;j<5;j++)
                    if (model.Count(j)>FordSatchel.Limit(model.Item(j)) || model.Count(j)<0) throw new Exception("Stack bounds");
            }
            Check(true,"1,600 mixed pocket operations conserved every item");
            var originalPositions=new Dictionary<Resident,Vector2>();
            foreach (var p in residents) originalPositions[p]=p.at;
            var savedFeet=feet;
            var savedSecond=secondTraveller;
            var savedPose=otherPose;
            var savedFacing=worldHeading;
            var savedAction=action;
            var sourcePose=CaptureTraveller();
            var message=runeMessage;
            float msgTime=messageUntil;
            bool oldTorch=false;
            Fixture fuelTest=null;
            try
            {
                ResetSatchelRound();
                wolfForm=false; morph=0;
                // Pick an open test lane on the real collision map; all checks use the village's normal line-of-sight.
                Vector2 lane=Vector2.zero;
                for (int y=80;y<map.height-40 && lane==Vector2.zero;y+=18)
                    for (int x=60;x<map.width-140;x+=24)
                    {
                        var start=new Vector2(x,y);
                        if (CanStand(start) && OpenSegment(start,start+Vector2.right*130) &&
                            OpenSegment(start,start+Vector2.up*16) && OpenSegment(start,start+Vector2.down*16))
                        { lane=start; break; }
                    }
                Check(lane!=Vector2.zero,"open contact lane found on the collision map");
                feet=localResident.at=lane;
                worldHeading=Vector2.right;
                var first=residents.Find(p=>p!=localResident && p!=secondTraveller);
                var another=residents.Find(p=>p!=localResident && p!=secondTraveller && p!=first);
                secondTraveller=first;
                otherPose=new TravellerPose {job=1,facing=Vector2.left,heading="West"};
                first.at=lane+Vector2.right*11;
                another.at=lane+Vector2.right*22;
                localResident.waitAtFire=0;
                for(int i=0;i<FordSatchel.Size;i++) Bag.RemoveAt(i,Bag.Count(i));
                void Equip(FordItem item,int n=1)
                {
                    if (Bag.Total(item)==0) AwardItem(item,n);
                    for(int i=0;i<FordSatchel.Size;i++)
                        if (Bag.Item(i)==item) { if(Bag.Active!=i) SelectItemSlot(i); break; }
                }
                Equip(FordItem.Bread,2);
                DrawItemInHand(localResident);
                Check(Owner(localResident).hand && Owner(localResident).hand.enabled &&
                    Owner(localResident).hand.sprite==pocketIcons[FordItem.Bread],"equipping attaches the matching drawing to the hand");
                localResident.waitAtFire=3;
                UpdateSatchel(Time.timeSinceLevelLoad,0,false);
                Check(ActiveSlot==-1 && !Owner(localResident).hand.enabled && ItemCount(FordItem.Bread)==2,
                    "warming stows the active drawing and preserves its stack");
                localResident.waitAtFire=0;
                Equip(FordItem.Bread);
                DropItemSlot(ActiveSlot,false);
                bool shared=false;
                WithSecondTraveller(()=>{
                    int before=ItemCount(FordItem.Bread);
                    shared=PickUpItem() && ItemCount(FordItem.Bread)==before+1;
                });
                Check(shared && ItemCount(FordItem.Bread)==1,"a different villager can pick up one dropped ration into a separate bag");
                UseActiveItem();
                Check(SatchelMovementScale>1 && SatchelStatusCount>0 && ItemCount(FordItem.Bread)==0,"bread restores a timed movement bonus");
                Equip(FordItem.Bread);
                Check(!CanUseHeldItemNow,"the bite prompt hides while the previous ration still warms the resident");
                Bag.Take(FordItem.Bread,1);
                Equip(FordItem.WispSalt,2);
                RefreshFocus(false);
                Check(Owner(localResident).focus==first && CanCycleItemTarget && CanUseHeldItemNow,"focus selects the nearest eligible resident");
                RefreshFocus(true);
                Check(Owner(localResident).focus==another,"focus cycles among nearby visible residents");
                UseActiveItem();
                Check(Owner(another).markEnd>Time.timeSinceLevelLoad && Bag.Total(FordItem.WispSalt)==1,"salt is consumed and marks only the selected villager");
                float now=Time.timeSinceLevelLoad;
                for(int i=0;i<40;i++)
                {
                    another.at+=Vector2.right*(i%16<8 ? 8:-8);
                    AdvancePrints(now+i*.04f);
                }
                var tracks=hearthPrints.FindAll(t=>t.walker==another && t.kind==FordItem.WispSalt);
                Check(tracks.Count==30 && tracks.TrueForAll(p=>p.ink.enabled),
                    "salt keeps the last 30 visible prints independently of scent");
                AdvancePrints(now+8);
                Check(hearthPrints.Exists(p=>p.kind==FordItem.WispSalt),"salt tracks outlast ordinary prints");
                AdvancePrints(now+12);
                Check(!hearthPrints.Exists(p=>p.kind==FordItem.WispSalt),"aged salt prints return to the drawing pool");
                first.at=lane+Vector2.right*120;
                another.at=lane+Vector2.right*124;
                RefreshFocus(false);
                Check(Owner(localResident).focus==null,"leaving range clears an old focus");
                UseActiveItem();
                Check(ItemCount(FordItem.WispSalt)==1,"invalid use preserves the item");
                Vector2 obstruction=Vector2.zero;
                const int across=43;
                for (int y=100;y<map.height-50 && obstruction==Vector2.zero;y+=13)
                    for (int x=70;x<map.width-110;x+=17)
                    {
                        var near=new Vector2(x,y); var far=near+Vector2.right*across;
                        if (CanStand(near) && CanStand(far) && !OpenSegment(near,far)) { obstruction=near; break; }
                    }
                Check(obstruction!=Vector2.zero,"found two walkable points separated by actual scenery");
                feet=localResident.at=obstruction; first.at=obstruction+Vector2.right*across;
                Check(!IsValidFocus(first,74,FordItem.WispSalt),"scenery breaks line of sight even within spell range");
                feet=localResident.at=lane;
                first.at=lane+Vector2.right*14;
                Equip(FordItem.Crossbow);
                UseActiveItem();
                Check(watchBolts.Count==0 && !CanUseHeldItemNow,"unloaded crossbow cannot fire and has no firing chip");
                AwardItem(FordItem.Bolt,3);
                otherPose.wolf=true;
                UseActiveItem();
                Check(watchBolts.Count==1 && ItemCount(FordItem.Bolt)==2 && !IsSnaredResident(first) && !CanUseHeldItemNow,"bolt has flight time, firing chip waits for reload, and one round is spent");
                UpdateItemEffects(now+1);
                Check(IsSnaredResident(first) && WolfRepels(first)==1 && ResidentMovementScale(first)==0,"bolt immobilizes the visible wolf and counts one repel");
                Owner(localResident).shotReady=0;
                UseActiveItem();
                Check(ItemCount(FordItem.Bolt)==2 && WolfRepels(first)==1,"repeat shot at an immobilized target spends no bolt");
                Owner(first).snareEnd=now-1;
                Check(ResidentMovementScale(first)>0,"restraint releases on expiry");
                UseActiveItem();
                first.at=lane+Vector2.right*42;
                UpdateItemEffects(now+1);
                Check(!IsSnaredResident(first) && WolfRepels(first)==1 && ItemCount(FordItem.Bolt)==1,
                    "a moving target can dodge a launched bolt");
                Equip(FordItem.Snare);
                UseActiveItem();
                Check(watchSnares.Count==1 && CanStand(watchSnares[0].at),"snare is placed on walkable ground");
                first.at=watchSnares[0].at;
                UpdateItemEffects(now+.15f);
                Check(!IsSnaredResident(first),"a newly set snare has an arming delay");
                UpdateItemEffects(now+1.1f);
                Check(IsSnaredResident(first) && WolfRepels(first)==2 && watchSnares[0].sprung>=0,"a crossing resident springs the snare exactly once");
                Owner(first).snareEnd=now-1;
                otherPose.wolf=false;
                Equip(FordItem.Flour); UseActiveItem(); first.at=dustCircles[0].at;
                UpdateItemEffects(now+1.2f);
                Check(Owner(first).markKind==FordItem.Flour && Owner(first).markEnd>now,"flour coats a passing person and reveals their tracks");
                wolfForm=true; morph=1;
                another.at=lane+Vector2.right*24;
                Check(WolfStrikeResident() && IsWoundedResident(first) && !WolfStrikeResident() && !IsWoundedResident(another),
                    "a second lunge during recovery cannot wound another villager");
                wolfForm=false; morph=0;
                Check(!WoundResident(first),"wound cannot be applied twice");
                Equip(FordItem.Bandage);
                Check(TryRescueNearby() && !IsWoundedResident(first) && ItemCount(FordItem.Bandage)==0,"bandage rescues a wounded partner before dawn");
                Check(WoundResident(first),"a rescued resident can be wounded later");
                SatchelDawn();
                Check(ResidentFallen(first) && !TryRescueNearby(),"an unrescued villager bleeds out at dawn");
                fuelTest=torches[0]; oldTorch=fuelTest.lit; fuelTest.lit=false;
                feet=(Vector2)fuelTest.position;
                Equip(FordItem.Oil);
                UseActiveItem();
                Check(fuelTest.lit && burningTorches.Contains(fuelTest.position) && ItemCount(FordItem.Oil)==0,
                    "oil lights an actual torch and consumes one flask");
                for(int i=0;i<5;i++) Bag.RemoveAt(i,Bag.Count(i));
                AwardItem(FordItem.Crossbow,5);
                int looseBefore=looseItems.Count;
                AwardItem(FordItem.Bandage,2);
                Check(looseItems.Count==looseBefore+1 && looseItems[^1].kind==FordItem.Bandage && looseItems[^1].count==2 &&
                    ItemCount(FordItem.Crossbow)==5 && !CanPocketNearest(looseItems[^1]),"quest overflow creates a real, reachable ground stack");
            }
            finally
            {
                if (fuelTest!=null)
                {
                    fuelTest.lit=oldTorch;
                    if (!oldTorch) burningTorches.Remove(fuelTest.position);
                    else if (!burningTorches.Contains(fuelTest.position)) burningTorches.Add(fuelTest.position);
                    torchLightsDirty=true;
                }
                foreach(var pair in originalPositions) { pair.Key.at=pair.Value; PoseFigure(pair.Key.figure,pair.Value); }
                feet=savedFeet; worldHeading=savedFacing; action=savedAction;
                wolfForm=sourcePose.wolf; morph=sourcePose.morph;
                secondTraveller=savedSecond; otherPose=savedPose;
                localResident.waitAtFire=0;
                ResetSatchelRound(); runeMessage=message; messageUntil=msgTime;
            }
        }
    }
}
#endif
