using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        public TextAsset runeClearings, hareTrails;
        public bool carriesWolfMark = true;
        [Serializable] private sealed class Clearing { public int x, y; public string zone; public Vector2 Point => new(x, y); }
        [Serializable] private sealed class TrailMap { public int step; public Clearing[] sites; }
        private enum StonePhase { Dormant, Charged, Spent, Falling }
        [Serializable] private sealed class Stone
        {
            public StonePhase phase;
            public bool debris;
            public float since = -20;
            [NonSerialized] public SpriteRenderer figure, remains;
        }
        [SerializeField, HideInInspector] private List<Stone> stones = new();
        [SerializeField, HideInInspector] private int runeCount;
        [SerializeField, HideInInspector] private bool wolfForm;
        [SerializeField, HideInInspector] private float morph;
        private Vector2 worldHeading = Vector2.up;
        private TrailMap wildMap;
        private Drawing cairn;
        private int nearbyStone = -1, closestCharged = -1;
        private bool usedAltar;
        private string runeMessage;
        private float messageUntil;
        private readonly List<int> solidAltars = new(5);
        private readonly List<string> districts = new();
        private bool MoonIsUp => timeOfDay >= Moonrise || timeOfDay < WatchDawn;
        private float WalkSpeed => (wolfForm ? 94 : 78) * (flatView && localResident != null ? SatchelMovementScale : 1f);
        private Drawing CurrentBody => library[wolfForm && morph >= 1 ? MonsterDrawingName : Professions[profession]];
        private bool ChangingShape => wolfForm ? morph < 1 : morph > 0;

        private void PrepareAltars()
        {
            cairn = library["RuneCairn"];
            foreach (var site in wildMap.sites) if (!districts.Contains(site.zone)) districts.Add(site.zone);
            if (stones.Count != wildMap.sites.Length)
            {
                stones.Clear();
                foreach (var site in wildMap.sites) stones.Add(new Stone());
                RaiseStones();
            }
            IndexSolidAltars();
            UpdateAltars(Time.timeSinceLevelLoad);
        }

        private void RaiseStones()
        {
            var selection = study?.Get(Draw.Altar, watchDay) ?? weather;
            // Five separate districts, one stone each. Falling stones are ineligible for the new day.
            for (int i = 0; i < districts.Count; i++)
            {
                int j = selection.Next(i, districts.Count);
                (districts[i], districts[j]) = (districts[j], districts[i]);
            }
            for (int i = 0; i < Mathf.Min(5, districts.Count); i++)
            {
                int first = -1, choices = 0;
                for (int j = 0; j < stones.Count; j++)
                {
                    if (wildMap.sites[j].zone != districts[i] || stones[j].phase != StonePhase.Dormant ||
                        (flatView && CouncilReservedForGathering(wildMap.sites[j].Point)) ||
                        Vector2.Distance(feet, wildMap.sites[j].Point) < 20) continue;
                    if (selection.Next(++choices) == 0) first = j;
                }
                if (first >= 0) { stones[first].phase = StonePhase.Charged; stones[first].since = -20; }
            }
        }

        private void NewRuneDay(float time)
        {
            foreach (var stone in stones)
                if (stone.phase is StonePhase.Charged or StonePhase.Spent) { stone.phase = StonePhase.Falling; stone.since = time; }
            runeCount = 0;
            if (wolfForm) worldHeading = FromScreen(ToScreen(worldHeading).x < 0 ? Vector2.left : Vector2.right);
            wolfForm = false;
            action = null;
            RaiseStones();
            IndexSolidAltars();
        }

        private void IndexSolidAltars()
        {
            solidAltars.Clear();
            for (int i=0; i<stones.Count; i++)
                if (stones[i].phase is StonePhase.Charged or StonePhase.Spent) solidAltars.Add(i);
        }

        private bool AltarBlocks(Vector2 p)
        {
            if (wildMap == null) return false;
            foreach (int i in solidAltars)
            {
                Vector2 d = p - wildMap.sites[i].Point;
                if (Mathf.Abs(d.x) < 13 && d.y > -8 && d.y < 3) return true;
            }
            return false;
        }

        private void FindStones()
        {
            nearbyStone = closestCharged = -1;
            float best = float.MaxValue;
            for (int i = 0; i < stones.Count; i++)
            {
                if (stones[i].phase != StonePhase.Charged) continue;
                float d = (feet - wildMap.sites[i].Point).sqrMagnitude;
                if (d >= best) continue;
                best = d;
                closestCharged = i;
            }
            if (best <= 30 * 30) nearbyStone = closestCharged;
        }

        private void TellRunes(string text, float time)
        {
            if (NetAuthority) netNotices[netActingPeer]=(text,time+2.6f);
            runeMessage = text;
            messageUntil = time + 2.6f;
        }

        private void PollRunes(float time, Keyboard keys)
        {
            FindStones();
            usedAltar = false;
            if (!carriesWolfMark || keys == null || wolfForm || ChangingShape) return;
            if (InteractPressed(keys) && nearbyStone >= 0)
            {
                usedAltar = true;
                if (runeCount < 3)
                {
                    var stone = stones[nearbyStone];
                    stone.phase = StonePhase.Spent;
                    stone.since = time;
                    runeCount++;
                    RememberCouncilWitness(localResident, CouncilSight.Rune);
                    TellRunes(runeCount == 3 ? (MoonIsUp ? "Печать полна · T — принять облик" : "Печать полна · дождитесь ночи") : "Руна снята с камня", time);
                    FindStones();
                }
                else TellRunes("Все три руны уже собраны", time);
            }
            if (!keys.tKey.wasPressedThisFrame) return;
            if (!MoonIsUp) TellRunes("Для превращения нужна ночь", time);
            else if (runeCount < 3) TellRunes("Для превращения нужны три руны", time);
            else
            {
                RememberCouncilWitness(localResident, CouncilSight.Change);
                wolfForm = true;
                runeCount = 0;
                action = null;
                // Preserve the side the traveller was facing for the profile animation.
                worldHeading = FromScreen(ToScreen(worldHeading).x < 0 ? Vector2.left : Vector2.right);
                heading = FacingFire(ToScreen(worldHeading));
                messageUntil = 0;
            }
        }

        private bool AdvanceMorph()
        {
            if (!ChangingShape) return false;
            var clip = library[Professions[profession]].Find("Transform");
            morph = Mathf.MoveTowards(morph, wolfForm ? 1 : 0, Time.deltaTime / clip.length);
            float clock = Mathf.Min(clip.length - .001f, clip.length * morph);
            if (flatView)
            {
                localResident.facing=FacingFire(ToScreen(worldHeading));
                DrawMonsterMorph(localResident,library[Professions[profession]],morph,Time.timeSinceLevelLoad);
            }
            else
            {
                player.flipX = ToScreen(worldHeading).x < 0;
                SetDrawing(player, clip.At(clock));
                PoseFigure(player, feet);
            }
            gaitTime = idleTime = 0;
            return true;
        }

        private void UpdateAltars(float time)
        {
            for (int i = 0; i < stones.Count; i++)
            {
                var s = stones[i];
                var at = wildMap.sites[i].Point;
                float age = time - s.since;
                if (s.phase == StonePhase.Falling && age >= cairn.Find("Fall").length)
                {
                    s.phase = StonePhase.Dormant;
                    s.debris = true;
                    if (s.figure) s.figure.enabled = false;
                }
                if (s.debris)
                {
                    if (!s.remains) s.remains = Place("Осколки алтаря", cairn.Find("Remains").frames[0], at, 0, false);
                    PoseFigure(s.remains, at + Vector2.right * 23 - FromScreen(Vector2.right * 17), 0, -3);
                }
                if (s.phase == StonePhase.Dormant) continue;
                var clip = s.phase == StonePhase.Charged ? cairn.Find("Lit") : s.phase == StonePhase.Falling
                    ? cairn.Find("Fall") : age < cairn.Find("Taken").length ? cairn.Find("Taken") : cairn.Find("Empty");
                var pose = clip.At(s.phase == StonePhase.Charged ? time + i * .73f : age);
                if (!s.figure) s.figure = Place("Рунный алтарь", pose, at, 0, false);
                s.figure.enabled = true;
                SetDrawing(s.figure, pose);
                float settle = s.phase == StonePhase.Falling ? Mathf.SmoothStep(0,1,age/cairn.Find("Fall").length) : 0;
                PoseFigure(s.figure, at + settle * (Vector2.right * 23 - FromScreen(Vector2.right * 17)));
            }
        }

        private static string Bearing(Vector2 offset)
        {
            const float diagonal = .4142f;
            string ns = Mathf.Abs(offset.y) > Mathf.Abs(offset.x)*diagonal ? (offset.y < 0 ? "С" : "Ю") : "";
            string ew = Mathf.Abs(offset.x) > Mathf.Abs(offset.y)*diagonal ? (offset.x < 0 ? "З" : "В") : "";
            return ns + ew;
        }

        private GUIStyle journeyText;
        private static readonly string[] CompassNames = { "С", "З", "Ю", "В" };
        private static readonly string[] FlatCompassNames = { "С", "СЗ", "З", "ЮЗ", "Ю", "ЮВ", "В", "СВ" };

        private void DrawJourney()
        {
            if (!Application.isPlaying || wildMap == null) return;
            float scale = Mathf.Clamp(Screen.height / 540f, .8f, 2.4f);
            var saved = GUI.matrix;
            GUI.matrix = Matrix4x4.Scale(new Vector3(scale,scale,1));
            float w = Screen.width / scale, h = Screen.height / scale;
            journeyText ??= new GUIStyle(GUI.skin.label) { fontSize = 12, alignment = TextAnchor.MiddleLeft,
                normal = { textColor = new Color32(228,218,192,255) } };
            void Wash(Rect area, Color32 colour) { GUI.color = colour; GUI.DrawTexture(area, Texture2D.whiteTexture); GUI.color = Color.white; }
            void Plaque(float x, float y, float width, string caption)
            {
                Wash(new Rect(x,y,width,22),new Color32(31,32,37,219));
                Wash(new Rect(x,y,2,22),new Color32(139,134,106,255));
                GUI.Label(new Rect(x+8,y,width-10,22),caption,journeyText);
            }
            if (carriesWolfMark)
            {
                string title = wolfForm ? vampireNight ? "Облик вампира" : "Облик оборотня" : "Руны   " + runeCount + " / 3";
                Plaque(10,10,122,title);
                if (!wolfForm)
                    for (int i=0; i<3; i++)
                    {
                        int x=99+10*i;
                        Color32 dye=i<runeCount ? new Color32(173,207,178,255) : new Color32(100,98,89,255);
                        Wash(new Rect(x,16,1,10),dye);
                        Wash(new Rect(x-1,18,1,2),dye); Wash(new Rect(x-2,17,1,2),dye);
                        Wash(new Rect(x+1,20,1,2),dye); Wash(new Rect(x+2,19,1,2),dye);
                    }
                if (!wolfForm && runeCount < 3 && closestCharged >= 0)
                    Plaque(10,34,165,Bearing(wildMap.sites[closestCharged].Point-feet)+"  ·  "+wildMap.sites[closestCharged].zone);
                else if (!wolfForm && runeCount == 3) Plaque(10,34,157,MoonIsUp ? "T  Принять облик" : "До темноты");
            }
            if (flatView) Plaque(w-109,10,99, "Q ‹   " + FlatCompassNames[flatView.CurrentBearing] + "   › E");
            else Plaque(w-88,10,78,CompassNames[quarterTurn]+"   ·   Q  ↶");
            string prompt = Time.timeSinceLevelLoad < messageUntil ? runeMessage : null;
            if (prompt == null && carriesWolfMark && !wolfForm && nearbyStone >= 0 && runeCount < 3) prompt = flatView ? "Пробел   Взять руну" : "E   Взять руну";
            if (prompt != null)
            {
                float size = journeyText.CalcSize(new GUIContent(prompt)).x + 20;
                Plaque((w-size)*.5f,h-57,size,prompt);
            }
            GUI.matrix = saved;
        }
    }
}
