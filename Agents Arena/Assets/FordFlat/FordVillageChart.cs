using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private sealed class ChartPlace
        {
            public string title;
            public Vector2 point;
            public JobPlace? job;
            public Worksite bench;
            public MarketKeeper market;
            public bool currentOrder;
        }

        private static readonly Color32 ChartPinInk = new(211, 162, 225, 255);
        private static readonly Color32 ChartPersonInk = new(73, 106, 108, 255);
        private static readonly string[] ChartRewards =
        {
            "2 склянки масла и зажжённый факел.",
            "2 хлеба, один остаётся у печи. Мука даёт ещё один.",
            "Повязка и соль. Ещё одна повязка остаётся у дома.",
            "2 мешка муки и пополнение запаса пекарни.",
            "Соль и указатель на раненого или руну на 40 секунд.",
            "Силок либо арбалет и 3 болта. Первый заказ чинит северный мост."
        };

        private readonly List<ChartPlace> chartPlaces = new();
        private static Texture2D chartPaper;
        private bool hudChart;
        private int chartSelection, chartOffer;
        private Vector2? chartPin;
        private string chartPinTitle;

        private static Rect ChartTab(float w) => new(Mathf.Floor(w / 2) - 152, 7, MobileTouchActive ? 37 : 53, 24);

        private static void DrawChartTab(Rect tab)
        {
            HudPanel(tab);
            float x = tab.x + (MobileTouchActive ? 8 : 6), y = tab.y + 6;
            Bar(x, y + 2, 7, 11, HudGold);
            Bar(x + 7, y, 7, 11, HudMuted);
            Bar(x + 14, y + 2, 7, 11, HudGold);
            Diamond(x + 10, y + 5, HudLeather);
            if (!MobileTouchActive) HudText(tab.x + 31, tab.y + 4, "F6", HudPaper);
        }

        private static Rect ChartWindow(float w, float h)
        {
            float width = Mathf.Min(832, w - 16), height = Mathf.Min(492, h - 16);
            return new Rect(Mathf.Floor((w - width) / 2), Mathf.Floor((h - height) / 2), width, height);
        }

        private static Rect ChartDetails(Rect window) => new(window.xMax - 251, window.y + 40, 237, window.height - 54);
        private static Rect ChartPicture(Rect window)
        {
            const float aspect = 2048f / 1408f;
            float availableWidth = ChartDetails(window).x - window.x - 20;
            float availableHeight = window.height - 77;
            float width = Mathf.Min(availableWidth, availableHeight * aspect), height = width / aspect;
            return new Rect(window.x + 12 + Mathf.Floor((availableWidth - width) / 2),
                window.y + 40 + Mathf.Floor((availableHeight - height) / 2), width, height);
        }

        private static Rect ChartClose(Rect window) => new(window.xMax - 54, window.y + 10, 40, 20);
        private static Rect ChartArrow(Rect details, bool next) =>
            new(next ? details.xMax - 29 : details.x + 8, details.y + 7, 21, 20);
        private static Rect ChartPinButton(Rect details) => new(details.x + 9, details.yMax - 29, details.width - 18, 21);

        private Vector2 ChartPoint(Rect picture, Vector2 point) =>
            new(picture.x + point.x / map.width * picture.width, picture.y + point.y / map.height * picture.height);

        private void OpenVillageChart()
        {
            hudHelp = false;
            chartPlaces.Clear();
            for (int i = 0; i < VillageJobSites.Length; i++)
            {
                var site = VillageJobSites[i];
                chartPlaces.Add(new ChartPlace { title = site.text, job = (JobPlace)i, point = jobApproaches[i] });
            }
            foreach (var bench in worksites)
            {
                var point = bench.door;
                var site = chartPlaces.Find(p => p.bench == null && WithinChartSite(point, p, bench.trade));
                if (site == null)
                    chartPlaces.Add(new ChartPlace { title = TradePlaces[bench.trade], point = point, bench = bench });
                else
                {
                    site.point = point;
                    site.bench = bench;
                }
            }
            foreach (var keeper in new[] { witchKeeper, engineerKeeper })
                if (keeper != null)
                    chartPlaces.Add(new ChartPlace { title = keeper.name, point = keeper.counter, market = keeper });

            chartSelection = 0;
            if (VillageJobWaypoint(out var target))
            {
                chartSelection = chartPlaces.Count;
                chartPlaces.Add(new ChartPlace { title = "Моё поручение", point = target, currentOrder = true });
            }
            chartOffer = 0;
            hudChart = true;
        }

        // Some trades have multiple doors. A field stop only inherits the workshop at that same place.
        private static bool WithinChartSite(Vector2 door, ChartPlace site, int trade) =>
            site.job.HasValue && (site.point - door).sqrMagnitude <= 55 * 55 && trade == (site.job.Value switch
            {
                JobPlace.OilYard or JobPlace.WestOil or JobPlace.SouthOil => 0,
                JobPlace.Bakehouse or JobPlace.EastBakehouse => 1,
                JobPlace.HerbClearing or JobPlace.HerbHouse => 2,
                JobPlace.Watermill => 3,
                JobPlace.Belfry => 4,
                JobPlace.Carpentry or JobPlace.WestCarpentry => 5,
                _ => -1
            });

        private bool UpdateVillageChart(float w, float h, Vector2 pointer, Keyboard keys, bool press)
        {
            if (!villageJobsReady || localResident == null || WaitingForOnlineWorld(FordNetSession.Active)) return false;
            bool toggle = keys?.f6Key.wasPressedThisFrame == true || !hudChart && press &&
                (hudHelp ? GuideChartButton(HelpWindow(w,h)).Contains(pointer) : ChartTab(w).Contains(pointer));
            if (!hudChart)
            {
                if (!toggle) return false;
                OpenVillageChart();
                return true;
            }
            var window = ChartWindow(w, h);
            bool help = keys?.f1Key.wasPressedThisFrame == true;
            if (toggle || help || keys?.escapeKey.wasPressedThisFrame == true ||
                press && (ChartClose(window).Contains(pointer) || !window.Contains(pointer)))
            {
                hudChart = false;
                hudHelp = help;
                hudClosedOn = Time.frameCount;
                return true;
            }
            var details = ChartDetails(window);
            if (keys?.leftArrowKey.wasPressedThisFrame == true || press && ChartArrow(details, false).Contains(pointer))
                SelectChartPlace((chartSelection + chartPlaces.Count - 1) % chartPlaces.Count);
            else if (keys?.rightArrowKey.wasPressedThisFrame == true || press && ChartArrow(details, true).Contains(pointer))
                SelectChartPlace((chartSelection + 1) % chartPlaces.Count);
            else if (press && ChartPinButton(details).Contains(pointer))
            {
                var place = chartPlaces[chartSelection];
                chartPin = chartPin == place.point ? null : place.point;
                chartPinTitle = chartPin.HasValue ? place.title : null;
            }
            else if (press && ChartPicture(window).Contains(pointer))
            {
                int index = ChartPlaceUnder(ChartPicture(window), pointer);
                if (index >= 0) SelectChartPlace(index);
            }
            else if (press && chartPlaces[chartSelection].market is MarketKeeper market)
                UpdateChartOffers(details, pointer, market);
            return true;
        }

        private int ChartPlaceUnder(Rect picture, Vector2 pointer)
        {
            int closest = -1;
            float best = 11 * 11;
            for (int i = 0; i < chartPlaces.Count; i++)
            {
                float distance = (ChartPoint(picture, chartPlaces[i].point) - pointer).sqrMagnitude;
                if (distance > best) continue;
                best = distance;
                closest = i;
            }
            return closest;
        }

        private void SelectChartPlace(int index)
        {
            chartSelection = index;
            chartOffer = 0;
        }

        private void DrawVillageChart(float w, float h, Vector2 pointer)
        {
            HudFill(new Rect(0, 0, w, h), new Color32(26, 22, 28, 160));
            var window = ChartWindow(w, h);
            HudPanel(window);
            HudText(window.x + 14, window.y + 11, "Карта деревни", HudGold);
            if (WatchRunning) HudCenter(window.center.x, window.y + 11, "Дозор продолжается", HudMuted);
            DrawChartButton(ChartClose(window), "Esc", pointer);
            var picture = ChartPicture(window);
            Bar(picture.x - 2, picture.y - 2, picture.width + 4, picture.height + 4, FolioRule);
            if (!chartPaper) chartPaper = Resources.Load<Texture2D>(HearthArt + "VillageChart");
            if (chartPaper) GUI.DrawTexture(picture, chartPaper);
            HudCenter(picture.x + 13, picture.y + 5, "С", FolioInk);
            Bar(picture.x + 12, picture.y + 20, 1, 8, FolioInk);

            int hovered = picture.Contains(pointer) ? ChartPlaceUnder(picture, pointer) : -1;
            for (int i = 0; i < chartPlaces.Count; i++)
                if (i != chartSelection) DrawChartPlace(picture, i, false);
            DrawChartPlace(picture, chartSelection, true);
            DrawChartPeople(picture, w, h, pointer, hovered);
            if (hovered >= 0) Hover(chartPlaces[hovered].title, "Выбрать место");
            var details = ChartDetails(window);
            DrawChartDetails(details, pointer);
            HudCenter(picture.center.x, window.yMax - 34, "Бирюзовый · вы    Синий · видимые жители", HudMuted);
            HudCenter(picture.center.x, window.yMax - 20, "Зелёная метка · поручение    Сиреневая · ваш маршрут", HudMuted);
        }

        private void DrawChartPlace(Rect picture, int index, bool selected)
        {
            var place = chartPlaces[index];
            var p = ChartPoint(picture, place.point);
            float x = Mathf.Round(p.x), y = Mathf.Round(p.y);
            Color mark = chartPin == place.point ? ChartPinInk : place.currentOrder ? HudJade :
                place.market != null ? HudGold : HudPaper;
            Bar(x - 4, y - 3, 8, 7, FolioInk);
            Diamond(x, y - 1, mark);
            if (!selected) return;
            string label = place.title;
            float width = Mathf.Min(picture.width - 10, HudMeasure(label) + 12);
            float left = Mathf.Clamp(x - width / 2, picture.x + 3, picture.xMax - width - 3);
            float top = y - 25 < picture.y ? y + 7 : y - 25;
            HudPanel(new Rect(left, top, width, 21));
            HudCenter(left + width / 2, top + 3, FitInk(label, width - 7), mark);
        }

        private bool ChartSeesResident(Resident person, float w, float h) =>
            person != null && person != localResident && VisibleHead(person, w, h, out _, out _) &&
            (WatchSpectating || OpenSegment(feet, person.at));

        private void DrawChartPeople(Rect picture, float w, float h, Vector2 pointer, int hoveredPlace)
        {
            foreach (var person in residents)
            {
                bool own = person == localResident && !WatchSpectating;
                if (!own && !ChartSeesResident(person, w, h)) continue;
                var p = ChartPoint(picture, own ? feet : person.at);
                if (!picture.Contains(p)) continue;
                bool monster = ResidentIsWolf(person) || NetMorphing(person);
                Color color = own ? new Color32(111, 205, 186, 255) : monster ? FolioRust : ChartPersonInk;
                Bar(Mathf.Round(p.x) - 4, Mathf.Round(p.y) - 4, 9, 9, HudInk);
                Bar(Mathf.Round(p.x) - 3, Mathf.Round(p.y) - 3, 7, 7, color);
                if (own || hoveredPlace >= 0 || (pointer - p).sqrMagnitude > 9 * 9) continue;
                Hover(monster ? "Существо в поле зрения" : VillageName(person),
                    IsWoundedResident(person) ? "Ранен · нужна повязка" : "В поле зрения");
            }
        }

        private static void DrawChartButton(Rect area, string label, Vector2 pointer)
        {
            HudFill(area, area.Contains(pointer) ? HudLeather : HudSocket);
            HudCenter(area.center.x, area.y + 3, label, HudPaper);
        }

        private void DrawChartDetails(Rect panel, Vector2 pointer)
        {
            const float margin = 9;
            var place = chartPlaces[chartSelection];
            HudPanel(panel);
            DrawChartButton(ChartArrow(panel, false), "‹", pointer);
            DrawChartButton(ChartArrow(panel, true), "›", pointer);
            HudCenter(panel.center.x, panel.y + 10, $"{chartSelection + 1} / {chartPlaces.Count}", HudMuted);
            float x = panel.x + margin, y = panel.y + 38, width = panel.width - 2 * margin;
            HudText(x, y, FitInk(place.title, width), HudGold);
            if (place.currentOrder)
                DrawChartOrder(x, y + 23, width);
            else if (place.market != null)
                DrawChartOffers(panel, pointer, place.market);
            else
                DrawChartSite(place, x, y + 23, width);
            DrawChartButton(ChartPinButton(panel), chartPin == place.point ? "Снять метку с компаса" : "Поставить метку на компас", pointer);
        }

        private void DrawChartOrder(float x, float y, float width)
        {
            var card = LocalVillageJob;
            if (card == null) return;
            var order = OrderFor(card);
            var step = StopFor(card);
            HudText(x, y, FitInk(order.title, width), HudJade);
            HudText(x, y + 20, $"Шаг {card.stage + 1} из {order.stops.Length} · клавиша M", HudPaper);
            HudText(x, y + 40, FitInk(VillageJobSites[(int)step.place].text, width), HudMuted);
            DrawWrapped(x, y + 61, step.note, width, HudPaper);
            DrawWrapped(x, y + 107, $"Награда за весь заказ · {order.wage} мон. и {ItemName(order.reward)}.", width, HudGold);
        }

        private void DrawChartSite(ChartPlace place, float x, float y, float width)
        {
            if (place.bench is Worksite bench)
            {
                HudText(x, y, FitInk(WorkTitles[bench.trade] + " · G", width), HudJade);
                string access = bench.trade == profession ? "Ваше ремесло · бесплатно" : TradeNames[bench.trade] + " · бесплатно";
                HudText(x, y + 19, access, HudMuted);
                DrawWrapped(x, y + 41, "Награда · 2 мон. " + ChartRewards[bench.trade], width, HudPaper);
                y += 96;
            }
            switch (place.job)
            {
                case JobPlace.Belfry:
                    DrawWrapped(x, y, "В сумерках C созывает сход у колокола.", width, HudGold);
                    y += 34;
                    break;
                case JobPlace.NorthBridge:
                    HudText(x, y, bridgeMended ? "Мост открыт" : "Откроется после работы плотника", HudJade);
                    y += 20;
                    break;
                case JobPlace.Ford:
                case JobPlace.Ferry:
                    HudText(x, y, "Переход между берегами", HudJade);
                    y += 20;
                    break;
            }
            if (!place.job.HasValue) return;
            int trade = profession;
            var sample = FindChartOrder(trade, place.job.Value);
            for (int i = 0; sample == null && i < VillageJobBook.Length; i++)
            {
                trade = i;
                sample = FindChartOrder(trade, place.job.Value);
            }
            if (sample == null) return;
            HudText(x, y, "Здесь бывает шаг поручения", HudMuted);
            HudText(x, y + 17, FitInk(sample.title, width), HudPaper);
            HudText(x, y + 34, FitInk(TradeNames[trade] + " · " + sample.wage + " мон. за весь заказ", width), HudPaper);
        }

        private static VillageOrder FindChartOrder(int trade, JobPlace place) =>
            Array.Find(VillageJobBook[trade], order => Array.Exists(order.stops, stop => stop.place == place));

        private static int ChartOfferRows(Rect panel) => Mathf.Max(2, Mathf.FloorToInt((panel.height - 163) / 19));
        private static Rect ChartOfferRow(Rect panel, int row) => new(panel.x + 9, panel.y + 99 + row * 19, panel.width - 18, 18);
        private static Rect ChartOfferArrow(Rect panel, bool next) =>
            new(next ? panel.xMax - 29 : panel.x + 9, panel.y + 74, 20, 19);

        private void UpdateChartOffers(Rect panel, Vector2 pointer, MarketKeeper market)
        {
            int rows = ChartOfferRows(panel);
            if (ChartOfferArrow(panel, false).Contains(pointer)) chartOffer = Mathf.Max(0, chartOffer / rows * rows - rows);
            if (ChartOfferArrow(panel, true).Contains(pointer))
                chartOffer = Mathf.Min((market.wares.Length - 1) / rows * rows, chartOffer / rows * rows + rows);
            int first = chartOffer / rows * rows;
            for (int i = 0; i < rows && first + i < market.wares.Length; i++)
                if (ChartOfferRow(panel, i).Contains(pointer)) chartOffer = first + i;
        }

        private void DrawChartOffers(Rect panel, Vector2 pointer, MarketKeeper market)
        {
            float x = panel.x + 9;
            HudText(x, panel.y + 58, MarketDay ? "Открыто днём · Enter у прилавка" : "Ночью закрыто", HudMuted);
            int rows = ChartOfferRows(panel), first = chartOffer / rows * rows;
            DrawChartButton(ChartOfferArrow(panel, false), "‹", pointer);
            DrawChartButton(ChartOfferArrow(panel, true), "›", pointer);
            HudCenter(panel.center.x, panel.y + 77, market == engineerKeeper ? "Рецепты и цены" : "Товары и цены", HudMuted);
            for (int i = 0; i < rows && first + i < market.wares.Length; i++)
            {
                var offer = market.wares[first + i];
                var row = ChartOfferRow(panel, i);
                if (row.Contains(pointer) || chartOffer == first + i) HudFill(row, HudLeather);
                string price = offer.price + " мон.";
                HudText(row.x + 4, row.y + 1, FitInk(ItemName(offer.item) + (offer.pieces > 1 ? " ×" + offer.pieces : ""),
                    row.width - HudMeasure(price) - 14), HudPaper);
                HudText(row.xMax - HudMeasure(price) - 4, row.y + 1, price, HudGold);
            }
            var recipe = market.wares[chartOffer];
            if (recipe.ingredients.Length > 0)
            {
                var ingredients = Array.ConvertAll(recipe.ingredients, i => ItemName(i.item) + " ×" + i.count);
                DrawWrapped(x, panel.y + 100 + rows * 19, string.Join(" · ", ingredients), panel.width - 18, HudJade);
            }
        }
    }
}
