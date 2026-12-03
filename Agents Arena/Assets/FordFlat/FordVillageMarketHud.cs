using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const int MarketRows = 4, RecipeSlotWidth = 36, RecipeSlotPitch = 39;
        private static readonly Dictionary<string, Sprite> marketHudInks = new();
        private static readonly HashSet<string> marketHudNames = new() {
            "Resin", "Cloth", "Copper", "Glass", "SilverDust", "SunPowder", "AshSeal", "MirrorCharm", "Trade", "Salvage"
        };
        private int marketPage;

        private static bool DrawMarketHearthArt(string art, float x, float y, int scale = 1)
        {
            if (!marketHudNames.Contains(art)) return false;
            if (!marketHudInks.TryGetValue(art, out var icon))
                marketHudInks.Add(art, icon = Resources.Load<Sprite>(HearthArt + art));
            if (!icon) return false;
            var texture = icon.texture;
            var cut = icon.rect;
            var uv = new Rect(cut.x / texture.width, cut.y / texture.height, cut.width / texture.width, cut.height / texture.height);
            GUI.DrawTextureWithTexCoords(new Rect(Mathf.Round(x), Mathf.Round(y), cut.width * scale, cut.height * scale), texture, uv);
            return true;
        }

        private void CloseMarket()
        {
            if (openMarket == null) return;
            openMarket = null;
            marketPage = 0;
            hudClosedOn = Time.frameCount;
            ForgetHudPress();
        }

        private bool UpdateMarketInput(float w, float h, Vector2 pointer, Keyboard keys, bool press)
        {
            if (WatchFinished || CouncilActive || CraftOpen || !MarketCanAct)
            {
                CloseMarket();
                return false;
            }

            bool toggle = keys?.enterKey.wasPressedThisFrame == true || keys?.numpadEnterKey.wasPressedThisFrame == true;
            if (!MarketOpen)
            {
                if (hudHelp || OnlineMenuOpen) return false;
                if (keys?.f5Key.wasPressedThisFrame == true) RequestMarket(MarketOperation.Salvage);
                if (!toggle) return false;
                openMarket = NearbyMarket();
                if (!MarketOpen) return false;
                marketPage = 0;
                ForgetHudPress();
                return true;
            }

            if (toggle || keys?.escapeKey.wasPressedThisFrame == true || NearbyMarket() != openMarket)
            {
                CloseMarket();
                return true;
            }

            var panel = MarketPanel(w, h);
            if (press && MarketClose(panel).Contains(pointer)) { CloseMarket(); return true; }

            int totalPages = (openMarket.wares.Length + MarketRows - 1) / MarketRows;
            bool previous = keys?.leftArrowKey.wasPressedThisFrame == true || press && MarketPrevious(panel).Contains(pointer);
            bool next = keys?.rightArrowKey.wasPressedThisFrame == true || press && MarketNext(panel).Contains(pointer);
            if (previous || next)
            {
                marketPage = Mathf.Clamp(marketPage + (previous ? -1 : 1), 0, totalPages - 1);
                return true;
            }
            if (!press) return true;

            int first = MarketRows * marketPage;
            for (int i = 0; i < MarketRows && first + i < openMarket.wares.Length; i++)
                if (MarketRow(panel, i).Contains(pointer))
                {
                    RequestMarket(openMarket == engineerKeeper ? MarketOperation.Make : MarketOperation.Buy, first + i);
                    break;
                }
            return true;
        }

        private static Rect MarketPanel(float w, float h)
        {
            float width = Mathf.Min(416, w - 14);
            return new Rect(Mathf.Floor((w - width) * .5f), Mathf.Max(4, Mathf.Floor((h - 210) * .5f)), width, 210);
        }

        private static Rect MarketClose(Rect p) => new(p.xMax - 27, p.y + 7, 19, 18);
        private static Rect MarketPrevious(Rect p) => new(p.x + 13, p.yMax - 29, 25, 20);
        private static Rect MarketNext(Rect p) => new(p.xMax - 38, p.yMax - 29, 25, 20);
        private static Rect MarketRow(Rect p, int i) => new(p.x + 10, p.y + 41 + 32 * i, p.width - 20, 30);

        private void DrawMarketCoinCount(float x, float y, int coins)
        {
            DrawMarketHearthArt("Trade", x, y);
            Tag(x + 19, y + 1, coins.ToString(), HudGold);
        }

        private void DrawTravelPurse(Vector2 pointer)
        {
            if (!marketReady || localResident == null) return;
            var at = new Vector2(9, 54);
            DrawMarketCoinCount(at.x, at.y, Owner(localResident).coins);
            if (new Rect(at.x, at.y, 58, 21).Contains(pointer)) Hover("Сбережения", "За работу в деревне. Принимают ведьма и инженер.");
        }

        private void DrawMarketHud(float w, float h, Vector2 pointer)
        {
            var panel = MarketPanel(w, h);
            HudPanel(panel);
            Rivet(panel.x + 5, panel.y + 5);
            Rivet(panel.xMax - 8, panel.yMax - 8);
            HudText(panel.x + 12, panel.y + 8, openMarket.name, HudPaper);

            var close = MarketClose(panel);
            HudPanel(close);
            HudCenter(close.center.x, close.y + 1, "×", close.Contains(pointer) ? HudGold : HudMuted);
            int coins = Owner(localResident).coins;
            DrawMarketCoinCount(panel.xMax - 104, panel.y + 7, coins);
            Bar(panel.x + 10, panel.y + 31, panel.width - 20, 1, HudRim);
            int first = MarketRows * marketPage;
            for (int i = 0; i < MarketRows && first + i < openMarket.wares.Length; i++)
            {
                var order = openMarket.wares[first + i];
                var row = MarketRow(panel, i);
                if (row.Contains(pointer)) HudPanel(row);
                HudIcon(row.x + 5, row.y + 5, order.item);
                string title = ItemName(order.item) + (order.pieces > 1 ? $" ×{order.pieces}" : "");
                float ingredientsAt = row.xMax - 48 - 3 * RecipeSlotPitch;
                float titleSpace = order.ingredients.Length > 0 ? ingredientsAt - row.x - 37 : row.width - 82;
                HudText(row.x + 32, row.y + 6, FitInk(title, titleSpace), HudPaper);
                if (row.Contains(pointer) && HudMeasure(title) > titleSpace)
                    Hover(title, openMarket.name);
                for (int k = 0; k < order.ingredients.Length; k++)
                {
                    var input = order.ingredients[k];
                    var socket = new Rect(ingredientsAt + k * RecipeSlotPitch, row.y + 3, RecipeSlotWidth, 24);
                    HudPanel(socket);
                    int onHand = Bag.Total(input.item);
                    HudIcon(socket.x + 2, socket.y + 2, input.item);
                    string need = input.count.ToString();
                    HudText(socket.xMax - 4 - HudMeasure(need), socket.y + 4, need, onHand >= input.count ? HudPaper : HudMuted);
                    if (socket.Contains(pointer)) Hover(ItemName(input.item), $"В сумке {onHand} · нужно {input.count}");
                }
                string cost = order.price.ToString();
                HudText(row.xMax - 28 - HudMeasure(cost), row.y + 7, cost, coins >= order.price ? HudGold : HudMuted);
                DrawMarketHearthArt("Trade", row.xMax - 26, row.y + 5);
            }
            var previous = MarketPrevious(panel);
            var next = MarketNext(panel);
            HudPanel(previous); HudPanel(next);
            HudCenter(previous.center.x, previous.y + 2, "<", previous.Contains(pointer) ? HudGold : HudMuted);
            HudCenter(next.center.x, next.y + 2, ">", next.Contains(pointer) ? HudGold : HudMuted);
            if (Time.timeSinceLevelLoad < messageUntil && !string.IsNullOrEmpty(runeMessage))
                HudCenter(panel.center.x, previous.y + 2, FitInk(runeMessage, panel.width - 98), HudJade);
            else
                HudCenter(panel.center.x, previous.y + 2, $"{marketPage + 1}/{(openMarket.wares.Length + MarketRows - 1) / MarketRows}", HudMuted);
        }
    }
}
