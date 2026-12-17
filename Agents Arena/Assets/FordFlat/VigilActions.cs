using System;
using System.Collections.Generic;
using System.Linq;
using Actor.Sdk;
using UnityEngine;
using VA = Actor.Protocol.Vigil.V1;
using Act = Actor.Protocol.Vigil.V1.ActionKind;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // These are client affordances. The server still checks distance,
        // ownership, resources and every stage via its normal command handlers.
        private void AddVigilActions(ICollection<Act> actions)
        {
            if (net.LocalPeer == net.OwnerPeer && net.Peers.Length >= 2 && !WatchRunning && !CraftOpen)
                actions.Add(Act.Start);
            if (WatchFinished || ResidentFallen(localResident)) return;
            float now = Time.timeSinceLevelLoad;
            if (CouncilActive)
            {
                var me = CouncilLocalSeat;
                if (me == null) return;
                if (MeetingsHeard && councilPhase == CouncilPhase.Discussion && now >= me.speechUntil - MeetingOverlap) actions.Add(Act.Speak);
                if (CanConfirmLocalCouncil && !me.readyToVote) actions.Add(Act.ReadyToVote);
                if (councilPhase == CouncilPhase.Voting && me.ballot == Uncast) actions.Add(Act.Vote);
                return;
            }
            if (OutsideReady) actions.Add(Act.Say);
            if (CraftOpen)
            {
                actions.Add(Act.Close);
                if (ResidentCanAct(localResident)) actions.Add(Act.Tool);
                return;
            }
            if (!ResidentCanAct(localResident) || ChangingShape) return;
            if (!WatchRunning) actions.Add(Act.Trade);
            if (CouncilCanRing) actions.Add(Act.Ring);
            if (VillageJobNear)
            {
                var card = LocalVillageJob;
                var stop = StopFor(card);
                if ((stop.work != JobWork.Inspect || card.readyAt <= now) &&
                    (stop.work != JobWork.Fresh || card.readyAt >= now) &&
                    (stop.work != JobWork.Supply || Bag.Total(stop.item) > 0))
                    actions.Add(Act.Job);
            }
            if (CraftNear) actions.Add(Act.Begin);
            var market = NearbyMarket();
            if (market != null) actions.Add(market == witchKeeper ? Act.Buy : Act.Make);
            if (NearbySalvage() >= 0) actions.Add(Act.Salvage);
            if (HurtVillagerNear() != null) actions.Add(Act.Rescue);
            if (carriesWolfMark && !wolfForm && runeCount == 3 && MoonIsUp) actions.Add(Act.Transform);
            if (carriesWolfMark && !wolfForm && runeCount < 3 && nearbyStone >= 0 ||
                wolfForm && WolfPreyNear() != null) actions.Add(Act.Interact);
            if (VampireForm && RoostAt(feet) >= 0 && Owner(localResident).flightReady <= now)
                actions.Add(Act.Fly);
            if (nearestTorch != null && (nearestTorch.lit || !WatchRunning || Bag.Total(FordItem.Oil) > 0))
                actions.Add(Act.Torch);
            if (!CanHold(localResident)) return;
            if (CanPocketNearest(NearestLooseItem())) actions.Add(Act.Pickup);
            if (Enumerable.Range(0, FordSatchel.Size).Any(i => CountAt(i) > 0))
            {
                actions.Add(Act.Select);
                actions.Add(Act.Drop);
                actions.Add(Act.Swap);
            }
            if (ActiveSlot < 0) return;
            if (UseRadius(Bag.Equipped) <= 0)
            {
                if (CanUseHeldItemNow) actions.Add(Act.Use);
            }
            else if (residents.Any(VigilUsableOn) || Bag.Equipped == FordItem.Bandage && Owner(localResident).patrolBleeding)
                actions.Add(Act.Use);
        }

        private bool VigilUsableOn(Resident target)
        {
            if (!VigilTarget(target)) return false;
            return Bag.Equipped switch
            {
                FordItem.SunPowder => Owner(target).dazzledUntil <= Time.timeSinceLevelLoad,
                FordItem.Crossbow => Owner(localResident).shotReady <= Time.timeSinceLevelLoad &&
                    Bag.Total(FordItem.Bolt) > 0 && !IsSnaredResident(target) && !IsWoundedResident(target),
                _ => true
            };
        }

        private CommandOutcome VigilVoice(CommandContext context, VA.VoiceCommand command)
        {
            bool council = command.Voice == "council";
            if (command.Target < 0 || council && command.Target != 0)
                return CommandOutcome.Rejected("InvalidListener", "Choose a current local listener.");
            return VigilAct(context, new VA.ActionCommand
            {
                Expected = command.Expected,
                Kind = council ? Act.Speak : Act.Say,
                Text = command.Text, Target = command.Target, Voice = command.Voice
            });
        }

        private CommandOutcome VigilAct(CommandContext context, VA.ActionCommand command)
        {
            if (!VigilAccepts(command.Expected))
                return CommandOutcome.Rejected("WatchChanged", "A fresh observation from this phase is required.");
            var actions = new List<Act>(12);
            AddVigilActions(actions);
            if (!actions.Contains(command.Kind))
                return CommandOutcome.Rejected("Unavailable", "This interaction is currently unavailable.");
            if (!SubmitVigilAction(command, VigilLease(context)))
                return CommandOutcome.Rejected("InvalidAction", "Check the current item, target, stage and arguments.");
            return CommandOutcome.Accepted();
        }

        private bool SubmitVigilAction(VA.ActionCommand command, double deadline)
        {
            int slot = command.Slot - 1, to = command.OtherSlot - 1, index = command.Index;
            if (command.Kind is Act.Drop or Act.Swap or Act.Select)
                if (slot < 0 || slot >= FordSatchel.Size || CountAt(slot) == 0 ||
                    VigilItem(ItemAt(slot)) != command.Item) return false;
            switch (command.Kind)
            {
                case Act.Start: NetSendCommand(NetStart); break;
                case Act.Trade: NetSendCommand(NetTrade); break;
                case Act.Select: SelectItemSlot(slot); break;
                case Act.Swap:
                    if (slot == to || to < 0 || to >= FordSatchel.Size) return false;
                    MoveItemSlot(slot, to);
                    break;
                case Act.Drop: DropItemSlot(slot, command.WholeStack); break;
                case Act.Pickup: NetSendCommand(NetPickup); break;
                case Act.Use:
                    if (ActiveSlot != slot || VigilItem(Bag.Equipped) != command.Item) return false;
                    if (Bag.Equipped == FordItem.Bandage && command.Target == 0 && Owner(localResident).patrolBleeding)
                    {
                        NetSendCommand(NetRescue);
                        break;
                    }
                    int target = 0;
                    if (UseRadius(Bag.Equipped) > 0)
                    {
                        var person = residents.Find(p => VigilUsableOn(p) && VigilHandle(p) == command.Target);
                        if (person == null) return false;
                        target = NetResidentId(person);
                    }
                    else if (command.Target != 0) return false;
                    NetSendCommand(NetUse, writer => writer.Write((ushort)target));
                    break;
                case Act.Rescue: NetSendCommand(NetRescue); break;
                case Act.Interact: NetSendCommand(NetInteract); break;
                case Act.Transform: NetSendCommand(NetTransform); break;
                case Act.Torch: NetSendCommand(NetTorch); break;
                case Act.Fly:
                    if (index < 0 || index >= roosts.Length || index == RoostAt(feet) || !roostOpen[index]) return false;
                    NetSendCommand(NetBatFlight, w => w.Write((byte)index));
                    break;
                case Act.Salvage: RequestMarket(MarketOperation.Salvage); break;
                case Act.Buy:
                case Act.Make:
                    bool purchase = command.Kind == Act.Buy;
                    var stock = purchase ? WitchStock : EngineerRecipes;
                    if (index < 0 || index >= stock.Length || stock[index].price > Owner(localResident).coins ||
                        !CanAffordIngredients(stock[index], Bag)) return false;
                    RequestMarket(purchase ? MarketOperation.Buy : MarketOperation.Make, index);
                    break;
                case Act.Job:
                    var card = LocalVillageJob;
                    if (card == null || card.offer != command.Offer || card.stage != command.Stage ||
                        (card.readyAt > 0) != command.Measuring) return false;
                    SubmitVillageJob();
                    break;
                case Act.Begin:
                    StopVigilRoute();
                    NetSendCommand(CraftCommand, w => w.Write((byte)WorkMessage.Begin));
                    break;
                case Act.Close:
                    ReleaseVigilTool();
                    NetSendCommand(CraftCommand, w => w.Write((byte)WorkMessage.Close));
                    break;
                case Act.Tool: return SubmitVigilTool(command, deadline);
                case Act.Ring: return TryRingCouncil();
                case Act.Say:
                    return SpeakOutside(OutsideMode(command.Voice), command.Target, command.Text);
                case Act.Speak:
                    if (command.Text.Length > MeetingLetters || command.Text.Any(c => char.IsControl(c) ||
                        char.IsSurrogate(c) || c == '<' || c == '>')) return false;
                    return CouncilSpeak(command.Text);
                case Act.ReadyToVote: return SetCouncilReady(true, councilDiscussionRevision);
                case Act.Vote:
                    if (index < 0 || index > CouncilSeats.Count) return false;
                    return CouncilVote(index - 1);
                default: return false;
            }
            return true;
        }

        private bool SubmitVigilTool(VA.ActionCommand command, double deadline)
        {
            CraftButtons edge;
            switch (command.Tool)
            {
                case "left": edge = CraftButtons.Left; break;
                case "right": edge = CraftButtons.Right; break;
                case "up": edge = CraftButtons.Up; break;
                case "down": edge = CraftButtons.Down; break;
                case "press": edge = CraftButtons.Press; break;
                case "turn": edge = CraftButtons.Turn; break;
                case "undo": edge = CraftButtons.Undo; break;
                case "release": case "": edge = 0; break;
                default: return false;
            }
            CraftHeld held;
            switch (command.Hold)
            {
                case "left": held = CraftHeld.Left; break;
                case "right": held = CraftHeld.Right; break;
                case "pour": held = CraftHeld.Pour; break;
                case "": held = 0; break;
                default: return false;
            }
            if (held != 0 && command.Tool != "" || command.Tool == "" && held == 0) return false;
            SendToolKeys(edge, held);
            vigilToolUntil = deadline;
            return true;
        }
    }
}
