#if UNITY_EDITOR
using System;
using System.Collections;
using System.IO;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        public void VerifyVillageMarket(Action<string> report)
        {
            if (!Application.isPlaying || !Application.isBatchMode || !marketReady || netHeadlessWorld)
                throw new InvalidOperationException("Run this verification in a disposable Play Mode village.");

            void Check(bool ok, string name)
            {
                if (!ok) throw new InvalidOperationException("Market: " + name);
                report("Market · " + name);
            }

            void Stand(Vector2 point) => feet = localResident.at = point;
            void EmptyBag()
            {
                for (int i = 0; i < FordSatchel.Size; i++) Bag.RemoveAt(i, Bag.Count(i));
            }

            float time = Time.timeSinceLevelLoad;
            timeOfDay = .46f;
            ResetMarketRound();
            UpdateMarketWorld(time,1);
            Check(witchKeeper.ink && engineerKeeper.ink && witchKeeper.notice && engineerKeeper.notice &&
                witchKeeper.ink.enabled && engineerKeeper.ink.enabled, "the witch and engineer use their painted walk/idle resources");
            Check(residents.TrueForAll(p=>p.figure!=witchKeeper.ink && p.figure!=engineerKeeper.ink), "the two keepers are outside combat targets");
            Check(CanStand(witchKeeper.counter) && CanStand(engineerKeeper.counter) && !CanStand(WitchStallAt), "stall has a solid foundation and both trade counters are reachable");
            EmptyBag();
            var pocket = Owner(localResident);
            pocket.coins = StartingCoins;
            AwardCoins(4);
            Check(pocket.coins == StartingCoins + 4, "pay belongs to the working resident");

            Stand(witchKeeper.counter);
            ApplyMarket(MarketOperation.Buy, 2);
            Check(Bag.Total(FordItem.Copper) == 1 && pocket.coins == 4, "witch trade grants purchased stock and takes the exact quote");
            ApplyMarket(MarketOperation.Buy, WitchStock.Length - 1);
            ApplyMarket(MarketOperation.Make, 0);
            ApplyMarket(MarketOperation.Buy, 99);
            Check(pocket.coins == 4 && Bag.Total(FordItem.AshSeal) == 0 && Bag.Total(FordItem.Bandage) == 0, "invalid quote, wrong counter or insufficient funds leave the purse and bag intact");
            Stand(flatView.StartAt);
            ApplyMarket(MarketOperation.Buy, 0);
            Check(pocket.coins == 4 && Bag.Total(FordItem.Resin) == 0, "remote command does not bypass counter distance");

            Stand(engineerKeeper.counter);
            EmptyBag();
            Bag.Add(FordItem.Oil, 1);
            Bag.Add(FordItem.Bread, 1);
            Bag.Add(FordItem.Flour, 1);
            Bag.Add(FordItem.Copper, 1);
            Bag.Add(FordItem.Cloth, 2);
            ApplyMarket(MarketOperation.Make, 0);
            Check(pocket.coins == 4 && Bag.Total(FordItem.Cloth) == 2 && Bag.Total(FordItem.Bandage) == 0, "an output that cannot fit does not take partial payment or ingredients");
            Bag.Take(FordItem.Cloth, 1);
            ApplyMarket(MarketOperation.Make, 0);
            Check(pocket.coins == 3 && Bag.Total(FordItem.Cloth) == 0 && Bag.Total(FordItem.Bandage) == 2, "crafting can fill the pocket its ingredients free");

            for (int i = 0; i < EngineerRecipes.Length; i++)
            {
                var recipe = EngineerRecipes[i];
                var retail = Array.Find(WitchStock, row => row.item == recipe.item);
                int cash = recipe.price;
                foreach(var ingredient in recipe.ingredients)
                    cash += Array.Find(WitchStock,row=>row.item==ingredient.item).price * ingredient.count;
                Check(cash * retail.pieces <= retail.price * recipe.pieces, "crafting is price-competitive for " + recipe.item);
            }

            timeOfDay = .84f;
            UpdateMarketDay();
            UpdateMarketWorld(time + 2, 1);
            Check(witchKeeper.notice.enabled && engineerKeeper.notice.enabled && !witchKeeper.ink.enabled && !engineerKeeper.ink.enabled, "night hides both keepers and shows the closed signs");
            ApplyMarket(MarketOperation.Make, 0);
            Check(pocket.coins == 3, "night rejects trading commands");

            var before = new int[villageSalvage.Length];
            for (int i = 0; i < before.Length; i++)
            {
                var cache = villageSalvage[i];
                before[i] = cache.site;
                Check(cache.site >= 0, "a salvage spot was selected in lane " + (i+1));
                Vector2 point = SalvageSites[i][cache.site];
                Check(cache.site >= 0 && CanStand(point) && cache.ink.enabled, "a walkable salvage site exists in lane " + (i+1));
            }
            EmptyBag();
            var first = villageSalvage[0];
            Stand(SalvageSites[0][first.site]);
            int goods = first.contents.count;
            var product = first.contents.item;
            ApplyMarket(MarketOperation.Salvage, 0);
            ApplyMarket(MarketOperation.Salvage, 0);
            Check(first.emptied && Bag.Total(product) == goods, "an opened cache can only grant its pre-rolled loot once");
            var blocked = villageSalvage[1];
            EmptyBag();
            Bag.Add(FordItem.Crossbow, 5);
            Stand(SalvageSites[1][blocked.site]);
            ApplyMarket(MarketOperation.Salvage, 0);
            Check(!blocked.emptied && Bag.Total(FordItem.Crossbow) == 5, "no free pocket leaves the cache available");

            using var wire = new MemoryStream();
            using var writer = new BinaryWriter(wire);
            NetWriteMarketState(writer, localResident);
            pocket.coins = 0;
            first.emptied = false;
            wire.Position = 0;
            using var reader = new BinaryReader(wire);
            NetReadMarketState(reader);
            Check(first.emptied && first.site == before[0] && pocket.coins == 3 && wire.Length == sizeof(ushort) + villageSalvage.Length,
                "wire snapshot carries this purse and shared cache state without exposing loot");

            timeOfDay = .28f;
            UpdateMarketDay();
            UpdateMarketWorld(time + 3, 1);
            for (int i = 0; i < before.Length; i++)
                Check(villageSalvage[i].site != before[i] && !villageSalvage[i].emptied, "dawn refreshes and moves cache " + (i+1));
            Check(witchKeeper.ink.enabled && engineerKeeper.ink.enabled && !witchKeeper.notice.enabled && !engineerKeeper.notice.enabled, "keepers reopen at dawn");
        }

        public IEnumerator VerifyVillageMarketInput(Action<string> report)
        {
            var keyboard = Keyboard.current;
            var mouse = Mouse.current;
            void Check(bool ok, string name)
            {
                if (!ok) throw new InvalidOperationException("Market input: " + name);
                report("Market · " + name);
            }
            IEnumerator Tap(Key key)
            {
                InputSystem.QueueStateEvent(keyboard, new KeyboardState(key));
                yield return null;
                yield return null;
                InputSystem.QueueStateEvent(keyboard, new KeyboardState());
                yield return null;
                yield return null;
            }

            timeOfDay = .46f;
            feet = localResident.at = witchKeeper.counter;
            for (int i = 0; i < FordSatchel.Size; i++) Bag.RemoveAt(i, Bag.Count(i));
            Owner(localResident).coins = StartingCoins;
            var pulse = Tap(Key.Enter);
            while (pulse.MoveNext()) yield return null;
            Check(MarketOpen, "Enter opens the nearby witch's panel through gameplay input");

            var screen = HudSurface;
            var scale = HudScale;
            Vector2 row = MarketRow(MarketPanel(screen.width / scale, screen.height / scale), 0).center;
            Vector2 pointer = new(screen.xMin + row.x * scale, screen.yMax - row.y * scale);
            InputSystem.QueueStateEvent(mouse, new MouseState { position = pointer }.WithButton(MouseButton.Left));
            yield return null;
            yield return null;
            InputSystem.QueueStateEvent(mouse, new MouseState { position = pointer });
            yield return null;
            yield return null;
            Check(MarketOpen && Bag.Total(FordItem.Resin) == 1 && Owner(localResident).coins == StartingCoins - 2,
                "clicking a row via the pointer state used by touch buys once");

            pulse = Tap(Key.Escape);
            while (pulse.MoveNext()) yield return null;
            Check(!MarketOpen, "Escape closes the panel and releases world controls");

            var cache = villageSalvage[0];
            feet = localResident.at = SalvageSites[0][cache.site];
            pulse = Tap(Key.F5);
            while (pulse.MoveNext()) yield return null;
            Check(cache.emptied, "F5 searches the cache through gameplay input");
        }
    }
}
#endif
