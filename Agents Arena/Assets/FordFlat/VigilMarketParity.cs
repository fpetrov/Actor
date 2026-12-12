#if UNITY_EDITOR
using System;
using System.Security.Cryptography;
using System.Text;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Purely synthetic pockets. Every offer is submitted separately to the
        // regular market at its own counter, then the initial state is restored.
        [Serializable] private sealed class MarketState
        {
            public int coins, selected, buy, make;
            public string[] items = new string[FordSatchel.Size];
            public int[] counts = new int[FordSatchel.Size];
        }

        [Serializable] private sealed class MarketReceipt
        {
            public int version = 1, seed = 2239;
            public MarketState[] states = new MarketState[512];
            public string sha256;
        }

        private static FordSatchel ExampleBag(int row, System.Random rng, out int coins)
        {
            var bag = new FordSatchel();
            coins = row;
            if (row < 19) return bag;
            row -= 19;
            if (row < EngineerRecipes.Length * 2)
            {
                var recipe = EngineerRecipes[row / 2];
                foreach (var ingredient in recipe.ingredients) bag.Add(ingredient.item, ingredient.count);
                bag.Select(0);
                coins = recipe.price - row % 2;
                return bag;
            }
            row -= EngineerRecipes.Length * 2;
            if (row < 4)
            {
                // Two cloth stacks. Only the equipped one is consumed first.
                bag.RestorePocket(0, FordItem.Cloth, 2);
                bag.RestorePocket(1, FordItem.Cloth, 1);
                bag.RestorePocket(2, FordItem.Flour, 6);
                bag.RestorePocket(3, FordItem.Bread, 6);
                bag.RestorePocket(4, FordItem.Bandage, row < 2 ? 6 : 5);
                bag.Select(row % 2);
                coins = 1;
                return bag;
            }

            int types = Enum.GetValues(typeof(FordItem)).Length;
            for (int i = 0; i < FordSatchel.Size; ++i)
            {
                if (row % 3 == 0 && rng.Next(3) == 0) continue;
                var item = (FordItem)rng.Next(1, types);
                bag.RestorePocket(i, item, rng.Next(1, FordSatchel.Limit(item) + 1));
            }
            bag.RestoreSelection(rng.Next(-1, FordSatchel.Size));
            coins = rng.Next(21);
            return bag;
        }

        public string VerifyVigilOffers(Action<string> report)
        {
            if (!Application.isPlaying || !Application.isBatchMode || netHeadlessWorld || !MarketDay)
                throw new InvalidOperationException("Expected disposable Play Mode market during daylight");
            var audit = new MarketReceipt();
            var rng = new System.Random(audit.seed);
            var outcomes = new StringBuilder();
            var purse = Owner(localResident);
            var old = new FordSatchel();
            old.CopyFrom(Bag);
            int coins = purse.coins;
            var position = feet;
            try
            {
                for (int row = 0; row < audit.states.Length; ++row)
                {
                    var state = audit.states[row] = new MarketState();
                    var input = ExampleBag(row, rng, out state.coins);
                    state.selected = input.Active + 1;
                    for (int i = 0; i < FordSatchel.Size; ++i)
                    {
                        state.items[i] = input.Item(i).ToString();
                        state.counts[i] = input.Count(i);
                    }
                    int Run(MarketKeeper keeper, MarketOperation op)
                    {
                        feet = localResident.at = keeper.counter;
                        if (NearbyMarket() != keeper) throw new InvalidOperationException("Missing counter");
                        int changed = 0;
                        for (int index = 0; index < keeper.wares.Length; ++index)
                        {
                            Bag.CopyFrom(input);
                            purse.coins = state.coins;
                            ApplyMarket(op, index);
                            if (purse.coins != state.coins) changed |= 1 << index;
                            outcomes.Append(purse.coins).Append('/').Append(Bag.Active + 1);
                            for (int i = 0; i < FordSatchel.Size; ++i)
                                outcomes.Append('/').Append(Bag.Item(i)).Append('=').Append(Bag.Count(i));
                            outcomes.Append('\n');
                        }
                        return changed;
                    }
                    state.buy = Run(witchKeeper, MarketOperation.Buy);
                    state.make = Run(engineerKeeper, MarketOperation.Make);
                }
            }
            finally
            {
                feet = localResident.at = position;
                Bag.CopyFrom(old);
                purse.coins = coins;
            }
            using var sha = SHA256.Create();
            var hash = sha.ComputeHash(Encoding.UTF8.GetBytes(outcomes.ToString()));
            audit.sha256 = BitConverter.ToString(hash).Replace("-", "").ToLowerInvariant();
            report("Vigil tested all market choices on " + audit.states.Length + " synthetic bags");
            return JsonUtility.ToJson(audit);
        }
    }
}
#endif
