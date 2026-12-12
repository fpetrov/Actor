#if UNITY_EDITOR
using System;
using System.Security.Cryptography;
using System.Text;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        [Serializable] private sealed class OfferChecks
        {
            public int version = 1, seed = 2239, bags = 512;
            public int attempts;
            public string sha256;
        }

        // Replay the same synthetic satchels as VerifyVigilOffers. Probe one coin
        // short, exact funding, and each single change of hand for a blocked draft.
        public string VerifyOfferAdvice(Action<string> report)
        {
            if (!Application.isPlaying || !Application.isBatchMode || netHeadlessWorld || !MarketDay)
                throw new InvalidOperationException("Expected a disposable daylight market");
            var receipt = new OfferChecks();
            var outcomes = new StringBuilder();
            var rng = new System.Random(receipt.seed);
            var purse = Owner(localResident);
            var saved = new FordSatchel();
            saved.CopyFrom(Bag);
            int balance = purse.coins;
            var position = feet;
            try
            {
                for (int row = 0; row < receipt.bags; row++)
                {
                    var input = ExampleBag(row, rng, out int coins);
                    void Probe(MarketKeeper keeper, MarketOperation op)
                    {
                        feet = localResident.at = keeper.counter;
                        if (NearbyMarket() != keeper) throw new InvalidOperationException("Missing counter");
                        for (int j = 0; j < keeper.wares.Length; j++)
                        {
                            var order = keeper.wares[j];
                            bool Attempt(int money, int select = -1)
                            {
                                Bag.CopyFrom(input);
                                if (select >= 0) Bag.Select(select);
                                purse.coins = money;
                                ApplyMarket(op, j);
                                receipt.attempts++;
                                if (purse.coins == money) return false;
                                if (purse.coins != money - order.price)
                                    throw new InvalidOperationException("Unexpected payment");
                                return true;
                            }
                            if (Attempt(order.price - 1))
                                throw new InvalidOperationException("Trade below the price");
                            bool funded = Attempt(order.price);
                            bool stocked = CanAffordIngredients(order, input);
                            int mask = 0;
                            if (stocked && !funded)
                                for (int p = 0; p < FordSatchel.Size; p++)
                                    if (input.Count(p) > 0 && Attempt(order.price, p)) mask |= 1 << p;
                            outcomes.Append(Math.Max(0, order.price - coins)).Append('/')
                                .Append(stocked ? 1 : 0).Append('/').Append(funded ? 1 : 0)
                                .Append('/').Append(mask).Append('\n');
                        }
                    }
                    Probe(witchKeeper, MarketOperation.Buy);
                    Probe(engineerKeeper, MarketOperation.Make);
                }
            }
            finally
            {
                feet = localResident.at = position;
                Bag.CopyFrom(saved);
                purse.coins = balance;
            }
            using var sha = SHA256.Create();
            var hash = sha.ComputeHash(Encoding.ASCII.GetBytes(outcomes.ToString()));
            receipt.sha256 = BitConverter.ToString(hash).Replace("-", "").ToLowerInvariant();
            report("Vigil tested trade advice with " + receipt.attempts + " market attempts");
            return JsonUtility.ToJson(receipt);
        }
    }
}
#endif
