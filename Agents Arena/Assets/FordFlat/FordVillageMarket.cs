using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const byte NetMarketCommand = 0x32;
        private const int StartingCoins = 3;
        private const float MarketReach = 34;
        private static readonly Vector2 WitchStallAt = new(535, 349);

        private enum MarketOperation : byte { Buy, Make, Salvage }

        private readonly struct Supply
        {
            public readonly FordItem item;
            public readonly int count;
            public Supply(FordItem item, int count) { this.item = item; this.count = count; }
        }

        private sealed class MarketOrder
        {
            public readonly FordItem item;
            public readonly int pieces, price;
            public readonly Supply[] ingredients;
            public MarketOrder(FordItem item, int pieces, int price, params Supply[] ingredients)
            {
                this.item = item;
                this.pieces = pieces;
                this.price = price;
                this.ingredients = ingredients;
            }
        }

        private sealed class MarketKeeper
        {
            public readonly string name, artwork;
            public readonly Vector2 door, counter, sign;
            public readonly MarketOrder[] wares;
            public Drawing drawing;
            public SpriteRenderer ink, notice;
            public float progress;
            public MarketKeeper(string name, string artwork, Vector2 door, Vector2 counter, Vector2 sign, MarketOrder[] wares)
            {
                this.name = name;
                this.artwork = artwork;
                this.door = door;
                this.counter = counter;
                this.sign = sign;
                this.wares = wares;
            }
        }

        private sealed class SalvageCache
        {
            public int site = -1;
            public bool emptied;
            public Supply contents;
            public SpriteRenderer ink;
        }

        private static readonly MarketOrder[] WitchStock = {
            new(FordItem.Resin, 1, 2), new(FordItem.Cloth, 1, 2), new(FordItem.Copper, 1, 3),
            new(FordItem.Glass, 1, 3), new(FordItem.SilverDust, 1, 4),
            new(FordItem.Oil, 1, 2), new(FordItem.Bread, 1, 2), new(FordItem.Bandage, 1, 3),
            new(FordItem.Bolt, 3, 4), new(FordItem.Snare, 1, 5), new(FordItem.WispSalt, 1, 7),
            new(FordItem.SunPowder, 1, 10), new(FordItem.Crossbow, 1, 12),
            new(FordItem.MirrorCharm, 1, 13), new(FordItem.AshSeal, 1, 18),
        };

        private static readonly MarketOrder[] EngineerRecipes = {
            new(FordItem.Bandage, 2, 1, new Supply(FordItem.Cloth, 1)),
            new(FordItem.Bolt, 3, 1, new Supply(FordItem.Copper, 1)),
            new(FordItem.Snare, 1, 1, new Supply(FordItem.Cloth, 1), new Supply(FordItem.Resin, 1)),
            new(FordItem.WispSalt, 1, 1, new Supply(FordItem.Resin, 1), new Supply(FordItem.SilverDust, 1)),
            new(FordItem.SunPowder, 1, 2, new Supply(FordItem.Glass, 1), new Supply(FordItem.Resin, 1), new Supply(FordItem.Oil, 1)),
            new(FordItem.Crossbow, 1, 3, new Supply(FordItem.Copper, 2), new Supply(FordItem.Resin, 1)),
            new(FordItem.MirrorCharm, 1, 3, new Supply(FordItem.Glass, 1), new Supply(FordItem.Copper, 1), new Supply(FordItem.SilverDust, 1)),
            new(FordItem.AshSeal, 1, 3, new Supply(FordItem.SilverDust, 2), new Supply(FordItem.Resin, 1), new Supply(FordItem.Cloth, 1)),
        };

        // Each group is a separate lane. The surveyed sites keep the road clear and leave
        // room around building foundations, furniture and every possible rune clearing.
        private static readonly Vector2[][] SalvageSites = {
            new Vector2[] { new(409,459), new(388,462), new(405,480), new(369,452) },
            new Vector2[] { new(639,657), new(705,662), new(606,651), new(722,651) },
            new Vector2[] { new(901,806), new(920,815), new(882,820), new(911,782) },
            new Vector2[] { new(1240,748), new(1260,748), new(1220,748), new(1220,768) },
            new Vector2[] { new(905,957), new(920,982), new(926,959), new(896,938) },
            new Vector2[] { new(1454,1056), new(1443,1082), new(1470,1071), new(1461,1096) },
        };

        private readonly SalvageCache[] villageSalvage = new SalvageCache[SalvageSites.Length];
        private readonly System.Random ordinaryMarketRandom = new();
        private System.Random marketRandom => study?.Get(Draw.Stock) ?? ordinaryMarketRandom;
        private MarketKeeper witchKeeper, engineerKeeper, openMarket;
        private Sprite salvageFull, salvageEmpty;
        private bool marketReady, marketWasNight;

        private bool MarketOpen => openMarket != null;
        private bool MarketDay => !MoonIsUp;

        private void AwardCoins(int amount)
        {
            if (amount <= 0 || localResident == null) return;
            var purse = Owner(localResident);
            purse.coins = Math.Min(999, purse.coins + amount);
        }

        private void PrepareVillageMarket()
        {
            witchKeeper = new MarketKeeper("Ларёк ведьмы", "Witch", new Vector2(532, 352), new Vector2(548, 369), new Vector2(556, 360), WitchStock);
            engineerKeeper = new MarketKeeper("Мастерская инженера", "Engineer", new Vector2(1018, 603), new Vector2(1021, 626), new Vector2(1034, 611), EngineerRecipes);
            if (!netHeadlessWorld)
            {
                if (library.TryGetValue("WitchStall", out var shop))
                    Place("WitchStall", shop.still, WitchStallAt, (int)WitchStallAt.y);
                PrepareMarketKeeper(witchKeeper);
                PrepareMarketKeeper(engineerKeeper);
                salvageFull = Resources.Load<Sprite>(HearthArt + "SalvageBox");
                salvageEmpty = Resources.Load<Sprite>(HearthArt + "SalvageBoxEmpty");
            }

            for (int i = 0; i < villageSalvage.Length; i++)
            {
                var cache = villageSalvage[i] = new SalvageCache();
                if (salvageFull)
                    cache.ink = Place("Утиль", salvageFull, SalvageSites[i][0], 0, false);
            }
            marketReady = true;
            ResetMarketRound();
        }

        private void PrepareMarketKeeper(MarketKeeper keeper)
        {
            if (library.TryGetValue(keeper.artwork, out var drawing))
            {
                keeper.drawing = drawing;
                keeper.ink = Place(keeper.artwork, drawing.still, keeper.counter, 0, false);
            }
            if (library.TryGetValue("ClosedNotice", out var sign))
                keeper.notice = Place("Закрыто", sign.still, keeper.sign, 0, false);
        }

        private bool MarketBlocks(Vector2 point)
        {
            Vector2 at = point - WitchStallAt;
            return Mathf.Abs(at.x) < 37 && at.y > -27 && at.y < 2;
        }

        private void ResetMarketRound()
        {
            CloseMarket();
            if (!marketReady) return;
            marketWasNight = !MarketDay;
            RerollSalvage();
            witchKeeper.progress = engineerKeeper.progress = MarketDay ? 1 : 0;
        }

        private void UpdateMarketDay()
        {
            if (!marketReady || NetGuest) return;
            if (marketWasNight && MarketDay) RerollSalvage();
            marketWasNight = !MarketDay;
        }

        private void UpdateMarketWorld(float time, float dt)
        {
            if (!marketReady || netHeadlessWorld) return;
            AnimateMarketKeeper(witchKeeper, time, dt);
            AnimateMarketKeeper(engineerKeeper, time, dt);
            for (int i = 0; i < villageSalvage.Length; i++)
            {
                var cache = villageSalvage[i];
                if (!cache.ink) continue;
                cache.ink.enabled = cache.site >= 0;
                if (!cache.ink.enabled) continue;
                Vector2 point = SalvageSites[i][cache.site];
                Sprite pose = cache.emptied && salvageEmpty ? salvageEmpty : salvageFull;
                if (cache.ink.sprite != pose) SetDrawing(cache.ink, pose);
                PoseFigure(cache.ink, point);
            }
        }

        private void AnimateMarketKeeper(MarketKeeper keeper, float time, float dt)
        {
            float goal = MarketDay ? 1 : 0;
            keeper.progress = Mathf.MoveTowards(keeper.progress, goal, dt * 1.7f);
            bool moving = keeper.progress != goal;
            if (keeper.notice)
            {
                keeper.notice.enabled = !MarketDay && keeper.progress == 0;
                if (keeper.notice.enabled) PoseFigure(keeper.notice, keeper.sign, 1);
            }
            if (!keeper.ink) return;
            keeper.ink.enabled = keeper.progress > 0;
            if (!keeper.ink.enabled) return;
            Vector2 position = Vector2.Lerp(keeper.door, keeper.counter, keeper.progress);
            Vector2 travel = ToScreen((keeper.counter - keeper.door) * (MarketDay ? 1 : -1));
            string direction = !moving ? "South" : Mathf.Abs(travel.x) > Mathf.Abs(travel.y)
                ? (travel.x < 0 ? "West" : "East") : (travel.y < 0 ? "North" : "South");
            var clip = keeper.drawing.Find((moving ? "Walk" : "Idle") + direction);
            Sprite pose = clip == null ? keeper.drawing.still : clip.At(time);
            if (keeper.ink.sprite != pose) SetDrawing(keeper.ink, pose);
            PoseFigure(keeper.ink, position);
        }

        private void RerollSalvage()
        {
            for (int i = 0; i < villageSalvage.Length; i++)
            {
                var cache = villageSalvage[i];
                var sites = SalvageSites[i];
                int start = marketRandom.Next(sites.Length);
                int old = cache.site;
                cache.site = -1;
                for (int attempt = 0; attempt < sites.Length; attempt++)
                {
                    int next = (start + attempt) % sites.Length;
                    if (next != old && CanStand(sites[next])) { cache.site = next; break; }
                }
                if (cache.site < 0 && old >= 0 && CanStand(sites[old])) cache.site = old;
                cache.emptied = false;
                cache.contents = RollSalvage();
            }
            if (NetAuthority) netNextState = 0;
        }

        private Supply RollSalvage()
        {
            int roll = marketRandom.Next(100);
            return roll switch
            {
                < 24 => new Supply(FordItem.Resin, marketRandom.Next(1, 3)),
                < 46 => new Supply(FordItem.Cloth, marketRandom.Next(1, 3)),
                < 65 => new Supply(FordItem.Copper, 1),
                < 80 => new Supply(FordItem.Glass, 1),
                < 87 => new Supply(FordItem.SilverDust, 1),
                < 93 => new Supply(FordItem.Oil, 1),
                < 97 => new Supply(FordItem.Flour, 1),
                _ => new Supply(FordItem.WispSalt, 1)
            };
        }

        private bool MarketCanAct => marketReady && satchelReady && localResident != null &&
            CanHold(localResident) && !WatchFinished && !CouncilActive;

        private MarketKeeper NearbyMarket()
        {
            if (!MarketCanAct || !MarketDay) return null;
            bool Reachable(MarketKeeper keeper) => (feet - keeper.counter).sqrMagnitude <= MarketReach * MarketReach &&
                OpenSegment(feet, keeper.counter);
            return Reachable(witchKeeper) ? witchKeeper : Reachable(engineerKeeper) ? engineerKeeper : null;
        }

        private int NearbySalvage()
        {
            if (!MarketCanAct) return -1;
            int nearest = -1;
            float reach = 29 * 29;
            for (int i = 0; i < villageSalvage.Length; i++)
            {
                var cache = villageSalvage[i];
                if (cache.site < 0 || cache.emptied) continue;
                Vector2 point = SalvageSites[i][cache.site];
                float distance = (point - feet).sqrMagnitude;
                if (distance < reach && OpenSegment(feet, point)) { reach = distance; nearest = i; }
            }
            return nearest;
        }

        private void RequestMarket(MarketOperation action, int choice = 0)
        {
            if (NetGuest)
            {
                NetSendCommand(NetMarketCommand, w => { w.Write((byte)action); w.Write((byte)choice); });
                return;
            }
            ApplyMarket(action, choice);
        }

        private void ApplyMarket(MarketOperation action, int choice)
        {
            if (!MarketCanAct) return;
            if (action == MarketOperation.Salvage)
            {
                int near = NearbySalvage();
                if (near >= 0) SearchSalvage(near);
                return;
            }
            if (action != MarketOperation.Buy && action != MarketOperation.Make) return;
            var keeper = NearbyMarket();
            if (keeper == null || (keeper == engineerKeeper) != (action == MarketOperation.Make) ||
                choice < 0 || choice >= keeper.wares.Length) return;

            var order = keeper.wares[choice];
            var owner = Owner(localResident);
            if (owner.coins < order.price) { ItemNotice("Не хватает монет"); return; }
            if (!CanAffordIngredients(order, owner.bag)) { ItemNotice("Не хватает материалов"); return; }

            // Build the complete trade on a copy. A crafting ingredient may free the very
            // pocket needed for its result. Failure never takes a partial payment or stack.
            var draft = new FordSatchel();
            draft.CopyFrom(owner.bag);
            foreach (var ingredient in order.ingredients) draft.Take(ingredient.item, ingredient.count);
            if (draft.Add(order.item, order.pieces) != order.pieces) { ItemNotice("В сумке нет места"); return; }
            owner.bag.CopyFrom(draft);
            owner.coins -= order.price;
            ItemNotice((action == MarketOperation.Make ? "Готово · " : "Куплено · ") + ItemName(order.item));
        }

        private static bool CanAffordIngredients(MarketOrder order, FordSatchel bag)
        {
            foreach (var ingredient in order.ingredients)
                if (bag.Total(ingredient.item) < ingredient.count) return false;
            return true;
        }

        private void SearchSalvage(int index)
        {
            var cache = villageSalvage[index];
            var loot = cache.contents;
            // The cache remains sealed when the entire find will not fit.
            if (Bag.RoomFor(loot.item) < loot.count) { ItemNotice("Освободи место в сумке"); return; }
            Bag.Add(loot.item, loot.count);
            cache.emptied = true;
            ItemNotice($"В утиле · {ItemName(loot.item)} ×{loot.count}");
            if (NetAuthority) netNextState = 0;
        }

        private void NetWriteMarketState(BinaryWriter w, Resident recipient)
        {
            w.Write((ushort)Owner(recipient).coins);
            foreach (var slot in villageSalvage)
                w.Write(slot == null || slot.site < 0 ? byte.MaxValue : (byte)(slot.site | (slot.emptied ? 128 : 0)));
        }

        private void NetReadMarketState(BinaryReader r)
        {
            int coins = r.ReadUInt16();
            if (localResident != null) Owner(localResident).coins = Math.Min(999, coins);
            for (int i = 0; i < villageSalvage.Length; i++)
            {
                byte packed = r.ReadByte();
                var cache = villageSalvage[i];
                if (cache == null) continue;
                int site = packed & 127;
                cache.site = site < SalvageSites[i].Length ? site : -1;
                cache.emptied = (packed & 128) != 0;
            }
        }
    }
}
