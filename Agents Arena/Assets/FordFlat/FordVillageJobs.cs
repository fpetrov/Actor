using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const byte JobCommand = 0x31;
        private const byte VillageExtensionVersion = 0xb1;
        private const int DailyOrderLimit = 2;
        private const float VillageJobReach = 24f;

        private sealed class JobCard
        {
            public int trade, offer, stage, completedToday;
            public int rotation, offset, stride;
            public float readyAt;
        }

        private readonly Dictionary<Resident, JobCard> jobCards = new();
        private readonly Vector2[] jobApproaches = new Vector2[VillageJobSites.Length];
        private readonly Vector2[] jobTorchApproaches = new Vector2[VillageJobSites.Length];
        private readonly Fixture[] jobTorches = new Fixture[VillageJobSites.Length];
        private JobCard remoteJob;
        private bool villageJobsReady, villageFieldOrderDone;

        private void PrepareVillageJobs()
        {
            for (int site = 0; site < VillageJobSites.Length; site++)
            {
                var about = VillageJobSites[site].approach;
                jobApproaches[site] = FindVillageJobApproach(about);
                float best = float.PositiveInfinity;
                foreach (var torch in torches)
                {
                    float distance = (about - (Vector2)torch.position).sqrMagnitude;
                    if (distance >= best) continue;
                    best = distance;
                    jobTorches[site] = torch;
                }
                if (jobTorches[site] != null)
                    jobTorchApproaches[site] = FindVillageJobApproach((Vector2)jobTorches[site].position + Vector2.up * 5f);
            }
            villageJobsReady = true;
        }

        // Choose a node on the shared passable trail near the door. The same placements are
        // used on the host and each client. Avoid clearings that can grow a new rune cairn.
        private Vector2 FindVillageJobApproach(Vector2 about)
        {
            int centre = Node(about);
            int radius = Mathf.CeilToInt(110f / wildMap.step);
            float best = float.PositiveInfinity;
            Vector2 spot = about;
            for (int y = Mathf.Max(0, centre / trailWidth - radius); y < Mathf.Min(trailHeight, centre / trailWidth + radius + 1); y++)
                for (int x = Mathf.Max(0, centre % trailWidth - radius); x < Mathf.Min(trailWidth, centre % trailWidth + radius + 1); x++)
                {
                    if (!OpenNode(x, y)) continue;
                    var candidate = TrailPoint(x + y * trailWidth);
                    float distance = (candidate - about).sqrMagnitude;
                    if (distance >= best || !CanStand(candidate)) continue;
                    bool altar = false;
                    foreach (var site in wildMap.sites)
                        if ((site.Point - candidate).sqrMagnitude <= 23 * 23) { altar = true; break; }
                    if (altar) continue;
                    best = distance;
                    spot = candidate;
                }
            return spot;
        }

        private void ForgetVillageJob(Resident person) => jobCards.Remove(person);
        private void ResetVillageJobs()
        {
            jobCards.Clear();
            remoteJob = null;
            villageFieldOrderDone = false;
        }

        private void VillageJobsAtDawn()
        {
            foreach (var card in jobCards.Values)
                card.completedToday = 0;
        }

        private JobCard EnsureVillageJob(Resident person, int trade)
        {
            if (!villageJobsReady || person == null || trade < 0 || trade >= VillageJobBook.Length) return null;
            if (!jobCards.TryGetValue(person, out var card))
            {
                // Traverse all eight offers once before repeating. Different residents
                // start at different offers, even when they share a profession.
                var offers = study?.Get(Draw.Order, NetPeerOf(person)) ?? workRandom;
                card = new JobCard { trade = -1, offset = offers.Next(8), stride = 2 * offers.Next(4) + 1 };
                jobCards.Add(person, card);
            }
            if (card.trade != trade)
            {
                card.trade = trade;
                card.stage = 0;
                card.readyAt = 0;
                SelectFirstVillageOrder(card);
            }
            if (!CouncilActive && card.stage > 0 && StopFor(card).work == JobWork.Fresh
                && Time.timeSinceLevelLoad > card.readyAt)
            {
                card.readyAt = 0;
                card.stage--;
            }
            return card;
        }

        private void SelectFirstVillageOrder(JobCard card)
        {
            int offset = card.offset;
            int best = int.MaxValue;
            for (int attempt = 0; attempt < VillageJobBook[card.trade].Length; attempt++)
            {
                int candidate = (offset + (card.rotation + attempt) * card.stride + card.trade) & 7;
                var initial = VillageJobBook[card.trade][candidate].stops[0];
                int nearbyOrders = 0;
                foreach (var other in jobCards.Values)
                {
                    if (other == card || other.trade < 0 || other.completedToday >= DailyOrderLimit) continue;
                    if ((JobWaypoint(initial) - JobWaypoint(StopFor(other))).sqrMagnitude < 104 * 104)
                        nearbyOrders++;
                }
                if (nearbyOrders >= best) continue;
                best = nearbyOrders;
                card.offset = (candidate - card.rotation * card.stride - card.trade) & 7;
                card.offer = candidate;
                if (best == 0) break;
            }
        }

        private JobCard LocalVillageJob => NetGuest ? remoteJob : EnsureVillageJob(localResident, profession);
        private static VillageOrder OrderFor(JobCard card) => VillageJobBook[card.trade][card.offer];
        private static JobStop StopFor(JobCard card) => OrderFor(card).stops[card.stage];
        private Vector2 JobWaypoint(JobStop stop) => stop.work == JobWork.Light && jobTorches[(int)stop.place] != null
            ? jobTorchApproaches[(int)stop.place]
            : jobApproaches[(int)stop.place];

        private bool JobCanApproach(Vector2 from, Vector2 to)
        {
            if ((to - from).sqrMagnitude > VillageJobReach * VillageJobReach) return false;
            return CanStand(Vector2.Lerp(from, to, .25f)) && CanStand(Vector2.Lerp(from, to, .5f))
                && CanStand(Vector2.Lerp(from, to, .75f));
        }

        private bool CanUseVillageJob => villageJobsReady && !wolfForm && !ChangingShape && !WatchFinished
            && !CouncilActive && !CraftOpen && ResidentCanAct(localResident);

        private bool VillageJobNear
        {
            get
            {
                if (!CanUseVillageJob) return false;
                var card = LocalVillageJob;
                return card != null && (card.completedToday < DailyOrderLimit || card.stage > 0)
                    && JobCanApproach(feet, JobWaypoint(StopFor(card)));
            }
        }

        private string VillageJobPrompt
        {
            get
            {
                var card = LocalVillageJob;
                if (card == null) return "Работа";
                var stop = StopFor(card);
                return stop.work switch
                {
                    JobWork.Gather => "Забрать",
                    JobWork.Deliver or JobWork.Fresh => "Доставить",
                    JobWork.Inspect => card.readyAt <= 0 ? "Осмотреть" : "Сверить",
                    JobWork.Supply => "Сдать",
                    JobWork.Light => "Огонь",
                    _ => "Работа"
                };
            }
        }

        private void HandleVillageJobInput(Keyboard keys)
        {
            if (keys?.mKey.wasPressedThisFrame != true || !VillageJobNear) return;
            SubmitVillageJob();
        }

        private void SubmitVillageJob()
        {
            var card = LocalVillageJob;
            if (NetGuest)
            {
                NetSendCommand(JobCommand, writer =>
                {
                    writer.Write((byte)card.trade);
                    writer.Write((byte)card.offer);
                    writer.Write((byte)card.stage);
                    writer.Write(card.readyAt > 0);
                });
            }
            else StepVillageJob(card);
        }

        private void NetVillageJobCommand(BinaryReader reader)
        {
            int trade = reader.ReadByte(), offer = reader.ReadByte(), stage = reader.ReadByte();
            bool measuring = reader.ReadBoolean();
            if (!CanUseVillageJob) return;
            var card = EnsureVillageJob(localResident, profession);
            if (card != null && card.trade == trade && card.offer == offer && card.stage == stage && (card.readyAt > 0) == measuring)
                StepVillageJob(card);
        }

        private void StepVillageJob(JobCard card)
        {
            if (!CanUseVillageJob || card.completedToday >= DailyOrderLimit && card.stage == 0) return;
            var stop = StopFor(card);
            if (!JobCanApproach(feet, JobWaypoint(stop))) return;
            float now = Time.timeSinceLevelLoad;
            if (stop.work == JobWork.Inspect)
            {
                if (card.readyAt == 0)
                {
                    card.readyAt = now + 1.25f;
                    ItemNotice("Осмотр начат. Подожди и сверь результат.");
                    return;
                }
                if (now < card.readyAt) return;
            }
            if (stop.work == JobWork.Fresh && now > card.readyAt)
            {
                card.readyAt = 0;
                card.stage--;
                ItemNotice("Срок доставки истёк. Вернись за новой пробой.");
                return;
            }
            if (stop.work == JobWork.Supply && !TakeItem(stop.item, 1))
            {
                ItemNotice("В сумке нет нужного припаса · " + ItemName(stop.item));
                return;
            }
            if (stop.work == JobWork.Light && jobTorches[(int)stop.place] is Fixture torch && !torch.lit)
                SetTorchLit(torch, true);

            if (stop.work == JobWork.Deliver && card.trade == 3 && (stop.place is JobPlace.Bakehouse or JobPlace.EastBakehouse))
                RestockVillageOven(JobWaypoint(stop));

            card.readyAt = 0;
            var order = OrderFor(card);
            bool complete = ++card.stage == order.stops.Length;
            if (complete)
            {
                card.completedToday++;
                card.rotation = (card.rotation + 1) & 7;
                card.offer = (card.offset + card.rotation * card.stride + card.trade) & 7;
                card.stage = 0;
                AwardCoins(order.wage);
                AwardItem(order.reward);
                RecordWatchFieldOrder();
                ItemNotice(order.title + " · +" + order.wage + " монет");
            }
            else
            {
                var next = StopFor(card);
                if (next.work == JobWork.Fresh)
                {
                    float straightDistance = Vector2.Distance(JobWaypoint(stop), JobWaypoint(next));
                    // Leave time to take the actual road when the two houses are across the river.
                    card.readyAt = now + Mathf.Max(16f, 10f + straightDistance / 26f);
                }
                ItemNotice("Дальше · " + VillageJobSites[(int)next.place].text);
            }
        }

        private void RestockVillageOven(Vector2 delivery)
        {
            // The regular baking puzzle uses the delivered flour at this particular oven.
            Worksite nearest = null;
            float best = 46 * 46;
            foreach (var site in worksites)
            {
                float distance = (site.door - delivery).sqrMagnitude;
                if (site.trade != 1 || distance >= best) continue;
                nearest = site;
                best = distance;
            }
            if (nearest != null) nearest.flour = Mathf.Min(3, nearest.flour + 1);
        }

        private bool VillageJobWaypoint(out Vector2 point)
        {
            var card = LocalVillageJob;
            bool active = CanUseVillageJob && card != null && card.completedToday < DailyOrderLimit;
            point = active ? JobWaypoint(StopFor(card)) : default;
            return active;
        }

        private void DrawVillageJobHud(float width, float height, Vector2 pointer)
        {
            var card = LocalVillageJob;
            if (!CanUseVillageJob || card == null) return;
            float panelWidth = Mathf.Min(width - 24, 273);
            float x = Mathf.Round((width - panelWidth) * .5f);
            const float y = 38, rowHeight = 17;
            var rect = new Rect(x, y, panelWidth, card.completedToday >= DailyOrderLimit ? rowHeight + 5 : rowHeight * 2 + 4);
            HudPanel(rect);
            if (card.completedToday >= DailyOrderLimit)
            {
                HudCenter(width * .5f, y + 4, "Работа на сегодня закончена", HudMuted);
                return;
            }

            var order = OrderFor(card);
            var stop = StopFor(card);
            string prefix = WatchRunning && FieldOrderRequired && !carriesWolfMark ? "Дозор · " : "";
            string caption = prefix + order.title + " · " + (card.stage + 1) + "/" + order.stops.Length + " · +" + order.wage;
            HudCenter(width * .5f, y + 4, FitInk(caption, panelWidth - 14), HudGold);
            bool nearby = JobCanApproach(feet, JobWaypoint(stop));
            string prompt;
            if (!nearby)
                prompt = VillageJobSites[(int)stop.place].text;
            else if (stop.work == JobWork.Inspect && card.readyAt > Time.timeSinceLevelLoad)
                prompt = "Осмотр…";
            else if (stop.work == JobWork.Fresh && card.readyAt < Time.timeSinceLevelLoad)
                prompt = "Вернуть пробу";
            else
                prompt = (MobileTouchActive ? "" : "M · ") + stop.note;
            if (stop.work == JobWork.Fresh)
                prompt += " · " + Mathf.CeilToInt(Mathf.Max(0, card.readyAt - Time.timeSinceLevelLoad)) + " с";
            HudCenter(width * .5f, y + 4 + rowHeight, FitInk(prompt, panelWidth - 14), nearby ? HudPaper : HudJade);
            if (rect.Contains(pointer)) Hover(VillageJobSites[(int)stop.place].text, stop.note);
        }

        private void NetWriteVillageExtensions(BinaryWriter writer, Resident recipient, float now)
        {
            writer.Write(VillageExtensionVersion);
            writer.Write(villageFieldOrderDone);
            var card = EnsureVillageJob(recipient, NetActorTrade(recipient));
            writer.Write(card != null);
            if (card != null)
            {
                writer.Write((byte)card.trade);
                writer.Write((byte)card.offer);
                writer.Write((byte)card.stage);
                writer.Write((byte)card.completedToday);
                writer.Write(card.readyAt > 0);
                writer.Write(NetLeft(card.readyAt, now));
            }
            NetWriteMarketState(writer, recipient);
        }

        private void NetReadVillageExtensions(BinaryReader reader, float now)
        {
            if (reader.BaseStream.Position == reader.BaseStream.Length)
            {
                remoteJob = null;
                return;
            }
            if (reader.ReadByte() != VillageExtensionVersion)
            {
                remoteJob = null;
                return;
            }
            villageFieldOrderDone = reader.ReadBoolean();
            if (reader.ReadBoolean())
            {
                remoteJob ??= new JobCard();
                int trade = reader.ReadByte(), offer = reader.ReadByte(), stage = reader.ReadByte(), completed = reader.ReadByte();
                bool measuring = reader.ReadBoolean();
                float left = reader.ReadSingle();
                if (trade >= VillageJobBook.Length || offer >= VillageJobBook[trade].Length
                    || stage >= VillageJobBook[trade][offer].stops.Length || completed > DailyOrderLimit)
                {
                    remoteJob = null;
                }
                else
                {
                    remoteJob.trade = trade;
                    remoteJob.offer = offer;
                    remoteJob.stage = stage;
                    remoteJob.completedToday = completed;
                    remoteJob.readyAt = measuring ? now + left : 0;
                }
            }
            else remoteJob = null;
            NetReadMarketState(reader);
        }
    }
}
