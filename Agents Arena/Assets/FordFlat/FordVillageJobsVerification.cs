#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        public void VerifyVillageJobs(Action<string> report)
        {
            VerifyVigilRoutes(report);
            void Require(bool condition, string failure)
            {
                if (!condition) throw new InvalidOperationException(failure);
            }

            var titles = new HashSet<string>();
            for (int trade = 0; trade < VillageJobBook.Length; trade++)
            {
                profession = trade;
                Require(VillageJobBook[trade].Length == 8, "Eight field orders per profession");
                for (int offer = 0; offer < VillageJobBook[trade].Length; offer++)
                {
                    ResetVillageJobs();
                    var card = EnsureVillageJob(localResident, trade);
                    card.offer = offer;
                    var order = OrderFor(card);
                    Require(titles.Add(order.title), "Duplicate field order: " + order.title);
                    var locations = new HashSet<JobPlace>();
                    int purse = Owner(localResident).coins;

                    feet = new Vector2(-100, -100);
                    StepVillageJob(card);
                    Require(card.stage == 0 && Owner(localResident).coins == purse, "Work completed from outside the village");

                    for (int stage = 0; stage < order.stops.Length; stage++)
                    {
                        var stop = StopFor(card);
                        locations.Add(stop.place);
                        feet = JobWaypoint(stop);
                        Require(CanStand(feet) && OpenNode(Node(feet) % trailWidth, Node(feet) / trailWidth),
                                "Job station lies outside the trail: " + stop.place);
                        if (stop.work == JobWork.Inspect)
                        {
                            StepVillageJob(card);
                            Require(card.readyAt > Time.timeSinceLevelLoad && card.stage == stage, "Inspection skipped");
                            card.readyAt = Time.timeSinceLevelLoad - .05f;
                        }
                        if (stop.work == JobWork.Supply)
                        {
                            for (int slot = 0; slot < FordSatchel.Size; slot++) Bag.RestorePocket(slot, FordItem.None, 0);
                            StepVillageJob(card);
                            Require(card.stage == stage, "Completed a supply order without the goods");
                            Require(Bag.Add(stop.item, 2) == 2, "Test supply could not be seeded");
                        }
                        if (stop.work == JobWork.Fresh && trade == 2)
                        {
                            card.readyAt = Time.timeSinceLevelLoad - .05f;
                            StepVillageJob(card);
                            Require(card.stage == stage - 1, "Expired delivery did not return to pickup");
                            feet = JobWaypoint(StopFor(card));
                            if (StopFor(card).work == JobWork.Inspect)
                            {
                                StepVillageJob(card);
                                card.readyAt = Time.timeSinceLevelLoad - .05f;
                            }
                            StepVillageJob(card);
                            Require(card.stage == stage, "Pickup retry did not restore delivery");
                            feet = JobWaypoint(stop);
                        }

                        StepVillageJob(card);
                        if (stop.work == JobWork.Light)
                            Require(jobTorches[(int)stop.place].lit, "Kindling did not light its world torch");
                        if (stage + 1 < order.stops.Length)
                        {
                            Require(card.stage == stage + 1 && Owner(localResident).coins == purse, "Work leg granted a premature wage");
                            if (stop.work == JobWork.Supply)
                                Require(Bag.Total(stop.item) == 1, "Supply did not consume one item");
                        }
                    }

                    Require(locations.Count >= 2, "Offer does not send its worker to another place");
                    Require(card.stage == 0 && card.completedToday == 1 && Owner(localResident).coins == purse + order.wage,
                            "Field order did not grant exactly one wage");
                }
            }
            report("All 48 profession orders ran with valid distinct map stops, correctly gated stages and exact payouts.");

            ResetVillageJobs();
            profession = 0;
            var packetCard = EnsureVillageJob(localResident, profession);
            packetCard.offer = 0;
            feet = JobWaypoint(StopFor(packetCard));
            using var command = new MemoryStream();
            using (var writer = new BinaryWriter(command, System.Text.Encoding.UTF8, true))
            {
                writer.Write((byte)0); writer.Write((byte)0); writer.Write((byte)0); writer.Write(false);
            }
            using var reader = new BinaryReader(command);
            command.Position = 0; NetVillageJobCommand(reader);
            Require(packetCard.stage == 1, "First received order command failed");
            command.Position = 0; NetVillageJobCommand(reader);
            Require(packetCard.stage == 1, "Duplicate command advanced a different leg");
            using var snapshot = new MemoryStream();
            using (var writer = new BinaryWriter(snapshot, System.Text.Encoding.UTF8, true))
                NetWriteVillageExtensions(writer, localResident, Time.timeSinceLevelLoad);
            snapshot.Position = 0;
            using (var fromRoom = new BinaryReader(snapshot))
                NetReadVillageExtensions(fromRoom, Time.timeSinceLevelLoad);
            Require(remoteJob != null && remoteJob.offer == 0 && remoteJob.stage == 1,
                    "The authoritative job state did not round-trip");

            packetCard.stage = 0;
            packetCard.completedToday = DailyOrderLimit;
            StepVillageJob(packetCard);
            Require(packetCard.stage == 0, "Daily wage limit did not block another order");
            VillageJobsAtDawn();
            StepVillageJob(packetCard);
            Require(packetCard.stage == 1, "Dawn did not reopen work");
            report("Command replay, private snapshot and the daily wage reset passed.");

            vigil = Vigil.OnWatch;
            watchJobs = 0;
            rivalTraveller = null;
            RecordWatchCraft();
            RecordWatchCraft();
            Require(!WatchOrderReady(false) && !WatchOrderReady(true),
                    "Two completed jobs are insufficient in the long watch");
            RecordWatchCraft();
            Require(WatchOrderReady(false) && !WatchOrderReady(true),
                    "Three indoor jobs satisfy the solo watch, while the network watch still needs a field order");
            int lastStage = OrderFor(packetCard).stops.Length;
            for (int stage = 1; stage < lastStage; stage++)
            {
                Require(packetCard.stage == stage, "The proof route stopped before reaching its last stop");
                feet = JobWaypoint(StopFor(packetCard));
                StepVillageJob(packetCard);
            }
            Require(WatchOrderReady(true) && villageFieldOrderDone,
                    "The network watch should accept a completed field route");
            report("The network watch needs three completed works, including a field order.");
        }
    }
}
#endif
