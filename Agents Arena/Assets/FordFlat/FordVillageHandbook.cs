#if UNITY_EDITOR
using System;
using System.Linq;
using UnityEngine;

namespace Actor.Presentation
{
    // Export only public, invariant rules. No resident, random assignment, map
    // instance, owner inventory, unrevealed cache contents or future event.
    public sealed partial class FordVillage
    {
        [Serializable] private sealed class RuleItem
        {
            public string id, name;
            public int stack;
            public float focusRadius;
        }

        [Serializable] private sealed class RuleCost
        {
            public string item;
            public int count;
        }

        [Serializable] private sealed class RuleSale
        {
            public string item;
            public int quantity, coins;
            public RuleCost[] ingredients;
        }

        [Serializable] private sealed class RuleStop
        {
            public string site, action, supply, instruction;
        }

        [Serializable] private sealed class RuleOrder
        {
            public string title, reward;
            public int coins;
            public RuleStop[] steps;
        }

        [Serializable] private sealed class RuleTrade
        {
            public string id, name, workshop, puzzle, instruction;
            public RuleOrder[] orders;
        }

        [Serializable] private sealed class Handbook
        {
            public int version = 1, pockets = FordSatchel.Size, initialCoins = StartingCoins,
                dailyOrders = DailyOrderLimit;
            public float orderReach = VillageJobReach, shopReach = MarketReach,
                bellStart = BellOpens, bellEnd = BellCloses, bellCooldown = BellCooldown,
                discussionSeconds = TalkSeconds, votingSeconds = VoteSeconds,
                flightSeconds = BatFlightSeconds, flightCooldown = BatCooldown,
                roostReach = RoostReach, walkSpeed = TravellerSpeed, changedSpeed = ChangedSpeed;
            public string[] roosts = RoostNames;
            public RuleItem[] items;
            public RuleSale[] shop, recipes;
            public RuleTrade[] trades;
        }

        private static RuleSale SaleRule(MarketOrder order) => new()
        {
            item = order.item.ToString(), quantity = order.pieces, coins = order.price,
            ingredients = order.ingredients.Select(s => new RuleCost
                {item = s.item.ToString(), count = s.count}).ToArray()
        };

        public static string ExportVigilHandbook()
        {
            var rules = new Handbook
            {
                items = Enum.GetValues(typeof(FordItem)).Cast<FordItem>().Where(item => item != FordItem.None)
                    .Select(item => new RuleItem
                    {
                        id = item.ToString(), name = ItemName(item), stack = FordSatchel.Limit(item),
                        focusRadius = UseRadius(item)
                    }).ToArray(),
                shop = WitchStock.Select(SaleRule).ToArray(),
                recipes = EngineerRecipes.Select(SaleRule).ToArray(),
                trades = VillageJobBook.Select((orders, trade) => new RuleTrade
                {
                    id = Professions[trade], name = TradeNames[trade], workshop = TradePlaces[trade],
                    puzzle = WorkTitles[trade], instruction = Instructions[trade],
                    orders = orders.Select(order => new RuleOrder
                    {
                        title = order.title, reward = order.reward.ToString(), coins = order.wage,
                        steps = order.stops.Select(stop => new RuleStop
                        {
                            site = VillageJobSites[(int)stop.place].text, action = stop.work.ToString(),
                            supply = stop.work == JobWork.Supply ? stop.item.ToString() : "",
                            instruction = stop.note
                        }).ToArray()
                    }).ToArray()
                }).ToArray()
            };
            return JsonUtility.ToJson(rules, true);
        }
    }
}
#endif
