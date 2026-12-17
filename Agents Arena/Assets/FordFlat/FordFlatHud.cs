using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const string HearthArt = "FordFlat/Hearth/";
        private const int BeltSlots = 5, PocketWidth = 38, PocketPitch = 42, BeltWidth = PocketPitch * 4 + PocketWidth;
        private static readonly Color32 HudInk = new(40, 33, 39, 255);
        private static readonly Color32 HudPanelBase = new(48, 40, 44, 249);
        private static readonly Color32 HudLeather = new(78, 58, 55, 255);
        private static readonly Color32 HudRim = new(112, 84, 70, 255);
        private static readonly Color32 HudPaper = new(239, 222, 188, 255);
        private static readonly Color32 HudMuted = new(193, 173, 151, 255);
        private static readonly Color32 HudGold = new(223, 173, 107, 255);
        private static readonly Color32 HudJade = new(169, 204, 168, 255);
        private static readonly Color32 HudSocket = new(55, 46, 48, 255);
        private static readonly string[] WindNames = { "С", "СВ", "В", "ЮВ", "Ю", "ЮЗ", "З", "СЗ" };
        // Tiny punch-stamped numerals belong on the welt, clear of both the item and its stack count.
        private static readonly int[] PocketStamps = { 0b010_110_010_010_111, 0b110_001_010_100_111,
            0b110_001_010_001_110, 0b101_101_111_001_001, 0b111_100_110_001_110 };

        [Serializable] private sealed class HearthAlphabet { public string alphabet; public int[] widths; }
        private static HearthAlphabet lettering;
        private static Texture2D letterAtlas;
        private static readonly Dictionary<char, int> glyphs = new();
        private bool hudHelp, hudDragged;
        private int hudPointerSlot = -1, hudClosedOn = -1, guideLeaf;
        private float pocketPressedAt;
        private bool InspectingPocket => MobileTouchActive && hudPointerSlot>=0 && !hudDragged &&
            Time.unscaledTime-pocketPressedAt>=.34f;
        private string tipName, tipDescription;
        private readonly struct HearthAction
        {
            public readonly string key, art, title;
            public HearthAction(string key,string art,string title) { this.key=key; this.art=art; this.title=title; }
        }
        private readonly HearthAction[] hearthActions = new HearthAction[16];
        [Serializable] private sealed class Fitting { public string name; public int x,y,w,h; }
        [Serializable] private sealed class FittingSheet { public Fitting[] cuts; }
        private static readonly Dictionary<string,Fitting> fittings = new();
        private static Texture2D fittingsInk;
        private static readonly string[] FaceFittings = {"Face0","Face1","Face2","Face3","Face4","Face5","Face6"};
        private static readonly string[] GearFittings = {"","Oil","Bread","Bandage","Flour","Crossbow","Bolt","Snare","WispSalt"};
        private Vector2 hudPress;
        private float pocketFocus = -1, pocketHighlight, runeImprint;
        private Resident hudTraveller;
        private bool HudConsumesInput => OnlineMenuOpen || MarketOpen || hudHelp || hudChart || voicePage || hudClosedOn == Time.frameCount;

        // The letterforms and world props both use their original integer grid. Very small
        // editor previews may use a reduced canvas; standalone's minimum window fits at 1x.
        private static Rect HudSurface
        {
            get
            {
                var bounds=new Rect(0,0,Screen.width,Screen.height);
                if (!MobileTouchActive) return bounds;
                var safe=Screen.safeArea;
                return safe.width>0 && safe.height>0 ? safe : bounds;
            }
        }
        // Screen and the Input System use the lower-left origin. The painted HUD starts at the top.
        private static Vector2 HudPoint(Vector2 screen,float scale) => HudPointOn(HudSurface,screen,scale);
        private static Vector2 HudPointOn(Rect safe,Vector2 screen,float scale) =>
            new Vector2(screen.x-safe.xMin,safe.yMax-screen.y)/scale;
        private static float PhoneHudScale(Rect safe) =>
            Mathf.Max(.1f,Mathf.Min(5f,Mathf.Min(safe.width/560f,safe.height/310f)));
        private static float HudScale => MobileTouchActive
            ? PhoneHudScale(HudSurface)
            : Mathf.Clamp(Mathf.Floor(Mathf.Min(Screen.width / 620f, Screen.height / 360f)), 1, 4);
        private static Rect BeltBounds(float w, float h) => new(Mathf.Floor((w - BeltWidth) * .5f), h - 57, BeltWidth, PocketWidth);
        private static Rect PocketBounds(Rect belt, int slot) => new(belt.x + slot * PocketPitch, belt.y, PocketWidth, PocketWidth);
        private static Rect HelpTab(float w) => new(w - 41, 7, 32, 42);
        private static Rect HelpWindow(float w, float h)
        {
            float width = Mathf.Min(482, w - 16);
            return new Rect(Mathf.Floor((w - width) * .5f), Mathf.Floor((h - 275) * .5f), width, 275);
        }
        private static int PocketUnder(Rect belt, Vector2 pointer)
        {
            for (int i = 0; i < BeltSlots; i++) if (PocketBounds(belt, i).Contains(pointer)) return i;
            return -1;
        }
        private void ForgetHudPress() { hudPointerSlot = -1; hudDragged = false; }

        private void OnApplicationFocus(bool focused)
        {
            if (!focused)
            {
#if UNITY_ANDROID || UNITY_EDITOR
                mobileTouch?.Clear();
#endif
                ForgetHudPress();
                // Android reports lost focus while showing our native input sheet.
                if (phoneKeyboard==null) { CloseCouncilDraft(); CloseVoicePage(); }
            }
        }

        private void UpdateFlatHudInput()
        {
            int charged = wolfForm ? 3 : runeCount;
            if (hudTraveller != localResident)
            {
                hudTraveller = localResident;
                runeImprint = charged;
                pocketFocus = ActiveSlot;
                pocketHighlight = ActiveSlot >= 0 ? 1 : 0;
                ForgetHudPress();
            }
            runeImprint = Mathf.MoveTowards(runeImprint, charged, Time.unscaledDeltaTime * 4.5f);
            var key = Keyboard.current;
            var mouse = Mouse.current;
            float scale = HudScale, w = HudSurface.width / scale, h = HudSurface.height / scale;
            if (HandleOnlineMenu(FordNetSession.Active,w,h,key,mouse)) { hudChart=false; CloseVoicePage(); CloseMarket(); ForgetHudPress(); return; }
            var pointer = mouse == null ? new Vector2(-1000, -1000) : HudPoint(mouse.position.ReadValue(),scale);
            bool press = mouse?.leftButton.wasPressedThisFrame == true;
            if (hudChart)
            {
                if (!CouncilActive && !CraftOpen && UpdateVillageChart(w,h,pointer,key,press)) { ForgetHudPress(); return; }
                hudChart = false;
            }
            if (UpdateVoiceInput(key,mouse,w,h,scale)) { ForgetHudPress(); return; }
            if (UpdateCouncilHudInput(key,mouse,w,h,scale)) { CloseMarket(); hudHelp=false; ForgetHudPress(); return; }
            if (CraftOpen) { CloseMarket(); hudHelp=false; ForgetHudPress(); return; }
            if (!MarketOpen && UpdateVillageChart(w,h,pointer,key,press)) { ForgetHudPress(); return; }
            if (UpdateMarketInput(w,h,pointer,key,press)) { ForgetHudPress(); return; }
            bool helpClick = press && (hudHelp ? !HelpWindow(w,h).Contains(pointer) || HelpCloseRect(HelpWindow(w,h)).Contains(pointer) : HelpTab(w).Contains(pointer));
            if (key?.f1Key.wasPressedThisFrame == true || (hudHelp && key?.escapeKey.wasPressedThisFrame == true) || helpClick)
            {
                hudHelp = !hudHelp;
                hudClosedOn = Time.frameCount;
                ForgetHudPress();
                return;
            }
            if (hudHelp)
            {
                if (key?.leftArrowKey.wasPressedThisFrame==true) guideLeaf=(guideLeaf+2)%3;
                if (key?.rightArrowKey.wasPressedThisFrame==true) guideLeaf=(guideLeaf+1)%3;
                if (press)
                    for (int i=0;i<3;i++) if (LeafTab(HelpWindow(w,h),i).Contains(pointer)) guideLeaf=i;
                ForgetHudPress();
                return;
            }
            if (key?.f2Key.wasPressedThisFrame == true || WatchFinished || !ResidentCanAct(localResident)) { ForgetHudPress(); return; }
            if (key != null)
            {
                for (int i = 0; i < BeltSlots; i++)
                    if (key[(Key)((int)Key.Digit1 + i)].wasPressedThisFrame) { SelectItemSlot(i); ForgetHudPress(); }
            }
            var belt = BeltBounds(w,h);
            int slot = PocketUnder(belt,pointer);
            if (press && slot >= 0) { hudPointerSlot = slot; hudPress = pointer; pocketPressedAt=Time.unscaledTime; hudDragged = false; }
            if (hudPointerSlot >= 0 && (pointer - hudPress).sqrMagnitude >= (MobileTouchActive ? 49 : 16))
                hudDragged = true;
            if (hudPointerSlot >= 0 && mouse?.leftButton.wasReleasedThisFrame == true)
            {
                if (hudDragged)
                {
                    if (slot >= 0 && slot != hudPointerSlot) MoveItemSlot(hudPointerSlot,slot);
                    else if (!new Rect(belt.x-8,belt.y-5,belt.width+16,belt.height+10).Contains(pointer)) DropItemSlot(hudPointerSlot);
                }
                else if (slot == hudPointerSlot && !InspectingPocket) SelectItemSlot(slot);
                ForgetHudPress();
            }
            else if (hudPointerSlot >= 0 && mouse?.leftButton.isPressed != true) ForgetHudPress();

            float blend = 1 - Mathf.Exp(-Time.unscaledDeltaTime * 19);
            if (ActiveSlot >= 0)
            {
                if (pocketFocus < 0 || pocketHighlight < .03f) pocketFocus = ActiveSlot;
                pocketFocus = Mathf.Lerp(pocketFocus, ActiveSlot, blend);
            }
            pocketHighlight = Mathf.Lerp(pocketHighlight, ActiveSlot >= 0 ? 1 : 0, blend);
        }

        private static void LoadLettering()
        {
            if (letterAtlas) return;
            letterAtlas = Resources.Load<Texture2D>(HearthArt + "Lettering");
            lettering = JsonUtility.FromJson<HearthAlphabet>(Resources.Load<TextAsset>(HearthArt + "LetteringMetrics").text);
            glyphs.Clear();
            for (int i = 0; i < lettering.alphabet.Length; i++) glyphs[lettering.alphabet[i]] = i;
        }
        private static int Glyph(char c) => glyphs.TryGetValue(c, out int i) ? i : glyphs['?'];
        private static float LetterScale(int size) => Mathf.Max(1, Mathf.Round(size / 16f));
        private static float HudMeasure(string text, int size = 16)
        {
            if (string.IsNullOrEmpty(text)) return 0;
            LoadLettering();
            int width = 0;
            foreach (char c in text) width += lettering.widths[Glyph(c)];
            return width * LetterScale(size);
        }
        private static void HudText(float x, float y, string text, Color color, int size = 16)
        {
            if (string.IsNullOrEmpty(text)) return;
            LoadLettering();
            x = Mathf.Round(x); y = Mathf.Round(y);
            Color last = GUI.color;
            GUI.color = HudPigment(color);
            float magnify = LetterScale(size);
            float cell = 16f / letterAtlas.height;
            foreach (char c in text)
            {
                int index = Glyph(c);
                if (c != ' ')
                {
                    var uv = new Rect((index % 16) / 16f, 1 - (index / 16 + 1) * cell, 1f / 16, cell);
                    GUI.DrawTextureWithTexCoords(new Rect(x, y, 16*magnify, 16*magnify),letterAtlas,uv);
                }
                x += lettering.widths[index] * magnify;
            }
            GUI.color = last;
        }
        private static void HudCenter(float x,float y,string text,Color color) => HudText(x-HudMeasure(text)/2,y,text,color);
        private static Color HudPigment(Color color) => QualitySettings.activeColorSpace==ColorSpace.Linear ? color.linear : color;
        private static void HudFill(Rect area, Color color)
        {
            Color last = GUI.color; GUI.color = HudPigment(color);
            GUI.DrawTexture(area, Texture2D.whiteTexture); GUI.color = last;
        }
        private static void Bar(float x,float y,float w,float h,Color color) => HudFill(new Rect(x,y,w,h),color);
        private static void HudPanel(Rect area)
        {
            // Cut corners echo the hardware on the village's chest lids and lamp bases.
            float x=area.x, y=area.y, w=area.width, h=area.height;
            Bar(x+2,y,w-4,h,HudInk); Bar(x,y+2,w,h-4,HudInk);
            Bar(x+2,y+2,w-4,h-4,HudPanelBase);
            Bar(x+3,y+1,w-6,1,HudRim); Bar(x+1,y+3,1,h-6,HudLeather);
            Bar(x+w-2,y+3,1,h-6,HudLeather); Bar(x+3,y+h-3,w-6,1,HudLeather);
        }
        private static void Rivet(float x,float y)
        {
            Bar(x,y,2,2,HudLeather); Bar(x,y,1,1,HudGold);
        }
        private static void Diamond(float x,float y,Color color)
        {
            Bar(x-1,y-2,2,6,color); Bar(x-2,y-1,4,4,color); Bar(x-3,y,6,2,color);
        }
        private static void LoadFittings()
        {
            if (fittingsInk) return;
            bool linear=QualitySettings.activeColorSpace==ColorSpace.Linear;
            fittingsInk=Resources.Load<Texture2D>(HearthArt+(linear?"FittingsLinear":"Fittings"));
            var sheet=JsonUtility.FromJson<FittingSheet>(Resources.Load<TextAsset>(HearthArt+"FittingsCuts").text);
            fittings.Clear();
            foreach (var cut in sheet.cuts) fittings[cut.name]=cut;
        }
        private static void DrawFitting(string key,float x,float y,int scale=1)
        {
            LoadFittings();
            if (string.IsNullOrEmpty(key)) return;
            if (!fittings.TryGetValue(key,out var cut)) { DrawMarketHearthArt(key,x,y,scale); return; }
            float w=fittingsInk.width,h=fittingsInk.height;
            var ink=new Rect(cut.x/w,1-(cut.y+cut.h)/h,cut.w/w,cut.h/h);
            GUI.DrawTextureWithTexCoords(new Rect(Mathf.Round(x),Mathf.Round(y),cut.w*scale,cut.h*scale),fittingsInk,ink);
        }
        private static string GearName(FordItem id) => (uint)id < GearFittings.Length ? GearFittings[(int)id] : id.ToString();
        private static void HudIcon(float x,float y,FordItem id,int zoom=1) => DrawFitting(GearName(id),x,y,zoom);
        private static string FitInk(string value,float width)
        {
            if (string.IsNullOrEmpty(value) || HudMeasure(value)<=width) return value;
            LoadLettering();
            float room = width-HudMeasure("…"), used=0;
            int last=0;
            while (last<value.Length && used+lettering.widths[Glyph(value[last])]<=room) used+=lettering.widths[Glyph(value[last++])];
            return value.Substring(0,last)+"…";
        }

        private void DrawFlatHud()
        {
            if (!Application.isPlaying || wildMap == null || Event.current.type != EventType.Repaint) return;
#if UNITY_ANDROID || UNITY_EDITOR
            DrawMobileWorld();
#endif
            DrawSunFlash();
            float scale = HudScale, w = HudSurface.width/scale, h = HudSurface.height/scale;
            var matrix = GUI.matrix; var tint = GUI.color;
            var safe=HudSurface;
            GUI.matrix=Matrix4x4.TRS(new Vector3(safe.xMin,Screen.height-safe.yMax,0),Quaternion.identity,new Vector3(scale,scale,1)); GUI.color=Color.white;
            try
            {
                var mouse = Mouse.current;
                var pointer=mouse==null ? new Vector2(-1000,-1000) : HudPoint(mouse.position.ReadValue(),scale);
                tipName=tipDescription=null;
                nicknamePanels.Clear();
                if (OnlineMenuOpen && FordNetSession.Active) { DrawOnlineMenu(w,h,FordNetSession.Active,pointer); DrawHoverNote(w,h,pointer); return; }
                if (WaitingForOnlineWorld(FordNetSession.Active))
                {
                    var session=FordNetSession.Active;
                    DrawLobbyTab();
                    string status=session.IsClientReady ? "Ждём деревню…" : session.Status;
                    FloatingCaption(w/2,h-44,string.IsNullOrEmpty(status)?"Открываем ворота…":status,HudGold,w-24);
                    return;
                }
                if (PatrolCeremony) { DrawPatrolBriefing(w,h); return; }
                if (CouncilActive) { DrawCouncilHud(w,h,pointer); DrawHoverNote(w,h,pointer); return; }
                if (CraftOpen) { DrawCraftGame(w,h); return; }
                if (MarketOpen) { DrawMarketHud(w,h,pointer); DrawHoverNote(w,h,pointer); return; }
                if (hudChart) { DrawVillageChart(w,h,pointer); DrawHoverNote(w,h,pointer); return; }
                DrawWindRose(w,pointer);
                DrawDuty(w,h,pointer);
                DrawTravelPurse(pointer);
                DrawVillageJobHud(w,h,pointer);
                if (FordNetSession.Active) { DrawLobbyTab(); }
                if (!voicePage)
                {
                    DrawBelt(w,h,pointer);
                    DrawMonsterHud(w,h);
                    if (!WatchFinished) DrawVillageActions(w,h,pointer);
                }
                if (!hudHelp && WatchRunning && localResident != null && !ResidentFallen(localResident))
                    DrawVigilVoices(w,h,pointer);
                if (hudHelp) DrawHearthGuide(w,h,pointer); else DrawHoverNote(w,h,pointer);
            }
            finally
            {
#if UNITY_ANDROID || UNITY_EDITOR
                if (mobileTouch!=null) DrawMobileControls();
#endif
                if (WatchFinished) DrawWatchOutcome(w,h);
                GUI.matrix=matrix; GUI.color=tint;
                if (!WatchFinished) DrawBatLens();
            }
        }

        // Map y grows south; camera yaw rotates this painted page in the same direction as its actors.
        private static float CompassDeviation(float yaw, Vector2 mapOffset) =>
            Mathf.DeltaAngle(-yaw, Mathf.Atan2(mapOffset.x,-mapOffset.y)*Mathf.Rad2Deg);

        private const int CompassMarkerSpacing = 8;
        private readonly (int x, Color color, int turn, bool bell)[] compassMarks = new (int, Color, int, bool)[6];

        private static int CompassMarkerSlot(int target, int left, int right, int remaining) =>
            Mathf.Clamp(target, left, right - remaining * CompassMarkerSpacing);

        private void DrawWindRose(float w,Vector2 pointer)
        {
            int middle = Mathf.FloorToInt(w/2);
            const int half=69, top=6, span=26;
            var plate=new Rect(middle-88,top,177,29);
            DrawFitting("Compass",plate.x,plate.y);
            float headingDegrees=-viewAngle;
            for (int tick=0; tick<32; tick++)
            {
                float delta=Mathf.DeltaAngle(headingDegrees,tick*11.25f);
                if (Mathf.Abs(delta)>90) continue;
                float x=Mathf.Round(middle+delta/90*half);
                bool major=(tick&3)==0;
                Bar(x,top+span-(major?8:6),1,major?3:2,major ? HudMuted : HudRim);
                if (major && Mathf.Abs(delta)<81) HudCenter(x,top+5,WindNames[tick/4],tick==0?HudGold:HudPaper);
            }
            int count = 0;
            void Marker(Vector2 target, Color color, bool bell = false)
            {
                var d=target-feet;
                if (d.sqrMagnitude<.001f) return;
                float delta=CompassDeviation(viewAngle,d);
                int x=Mathf.RoundToInt(middle+Mathf.Clamp(delta/90f,-1,1)*half);
                int turn = delta < -90 ? -1 : delta > 90 ? 1 : 0;
                int index = count++;
                while (index > 0 && compassMarks[index - 1].x > x)
                {
                    compassMarks[index] = compassMarks[index - 1];
                    index--;
                }
                compassMarks[index] = (x, color, turn, bell);
            }
            if (!CraftOpen && !wolfForm) Marker(CraftWaypoint, HudGold);
            if (VillageJobWaypoint(out var jobPoint)) Marker(jobPoint, HudJade);
            if (VampireForm && ClosestRoost(feet) is int roost && roost>=0)
                Marker(roosts[roost], HudJade);
            if (CouncilBellOpen) Marker(CouncilBellDoor, HudGold, true);
            bool signal=CraftBellSignal(out Vector2 signalPoint,out string signalLabel);
            if (signal) Marker(signalPoint, HudJade, true);
            if (chartPin.HasValue) Marker(chartPin.Value, ChartPinInk);

            // Keep every marker inside the compass, above the order card, even if several point to the same door.
            int left = middle - half;
            const int y = top + span - 3;
            for (int i = 0; i < count; i++)
            {
                var mark = compassMarks[i];
                int x = CompassMarkerSlot(mark.x, left, middle + half, count - i - 1);
                left = x + CompassMarkerSpacing;
                if (mark.turn != 0)
                {
                    Bar(x, y - 1, 1, 3, mark.color);
                    Bar(x + mark.turn, y, 1, 1, mark.color);
                    Bar(x - 2 * mark.turn, y - 2, 1, 5, mark.color);
                }
                else if (mark.bell)
                {
                    Bar(x - 2, y - 1, 5, 2, mark.color);
                    Bar(x - 1, y - 3, 3, 2, mark.color);
                    Bar(x, y + 1, 1, 1, mark.color);
                }
                else { Diamond(x, y, mark.color); Bar(x - 1, y, 2, 1, HudInk); }
            }
            if (plate.Contains(pointer))
                Hover(VampireForm ? "Зелёная · место взлёта" : "Золотая · мастерская     Зелёная · поручение",
                    chartPin.HasValue ? "Фиолетовая · " + chartPinTitle : signal ? signalLabel : CraftDestination);
        }
        private void DrawWatchOutcome(float w, float h)
        {
            float wide=Mathf.Min(w-20,Mathf.Max(192,HudMeasure(watchResult)+28));
            float x=Mathf.Floor((w-wide)/2), y=Mathf.Max(68,Mathf.Floor(h*.23f));
            HudPanel(new Rect(x,y,wide,59));
            HudCenter(w/2,y+5,WatchCaption,HudGold); HudCenter(w/2,y+22,FitInk(watchResult,wide-14),HudPaper);
            HudCenter(w/2,y+39,FitInk(NextWatchHint,wide-14),HudMuted);
        }

        private void DrawDuty(float w,float h,Vector2 pointer)
        {
            DrawFitting(FaceFittings[wolfForm?6:profession],8,6);
            if (new Rect(8,6,49,42).Contains(pointer))
                Hover(wolfForm?MonsterTitle:CraftRole,wolfForm?"До рассвета":CraftTitle+" · "+CraftDestination);
            var chart = ChartDial(w);
            float cx = chart.center.x, cy = chart.y + 20;
            DrawFitting("Dial", chart.x, chart.y);
            float turn=timeOfDay*2*Mathf.PI;
            float sx=Mathf.Round(cx+Mathf.Sin(turn)*7),sy=Mathf.Round(cy+Mathf.Cos(turn)*7);
            MoonIcon(sx-4,sy-4,MoonIsUp);
            bool chartHovered = chart.Contains(pointer);
            if (!MobileTouchActive)
                HudText(chart.x - HudMeasure("F6") - 6, cy - 7, "F6", chartHovered ? HudGold : HudPaper);
            if (chartHovered)
                Hover("Карта деревни", DayCaption() + (MobileTouchActive ? " · Коснуться" : " · F6 или щелчок"));
            var book=HelpTab(w);
            DrawFitting("Book",book.x+2,book.y);
            KeyCap(book.center.x,book.y+25,"F1");
            if (book.Contains(pointer)) Hover("Путевая книжка","F1   Ремесло, снаряжение и управление");
            if (WatchRunning)
            {
                DrawCouncilBellDial(w,pointer);
                float x = w - (MobileTouchActive ? 76 : 59), y = 84;
                if (carriesWolfMark) DrawFitting("Rune", x, y);
                string progress = carriesWolfMark ? $"{runeCount}/3" : $"Дела {watchJobs}";
                Tag(x + (carriesWolfMark ? 22 : 0), y + 2, progress, HudGold);
                if (new Rect(x, y, w - x, 22).Contains(pointer)) Hover(WatchCaption, WatchObjective);
            }
            if (secondTraveller!=null)
            {
                var p=new Rect(57,13,28,27);
                DrawFitting("Focus",p.x+3,p.y);
                KeyCap(p.center.x,p.y+16,"F2");
                if (p.Contains(pointer)) Hover(SecondTravellerSummary,"F2   Сменить героя");
            }
        }
        private string DayCaption() => timeOfDay < .24f || timeOfDay >= .78f ? "Ночь" :
            timeOfDay < .34f ? "Рассвет" : timeOfDay < .64f ? "День" : "Сумерки";
        private static void MoonIcon(float x,float y,bool night)
        {
            if (night)
            {
                Bar(x+2,y,4,1,HudPaper); Bar(x+1,y+1,3,1,HudPaper); Bar(x,y+2,3,4,HudPaper);
                Bar(x+1,y+6,4,2,HudPaper); Bar(x+3,y+8,4,1,HudMuted); Bar(x+5,y+6,3,1,HudPaper);
                Bar(x+8,y+4,1,2,HudPaper); Bar(x+7,y+5,1,1,HudPaper);
            }
            else
            {
                Diamond(x+5,y+4,HudGold); Bar(x+4,y-2,1,2,HudMuted); Bar(x+4,y+8,1,2,HudMuted);
                Bar(x-1,y+4,2,1,HudMuted); Bar(x+9,y+4,2,1,HudMuted);
            }
        }
        private static void Tag(float x,float y,string text,Color color)
        {
            if (string.IsNullOrEmpty(text)) return;
            float width=HudMeasure(text)+12;
            Bar(x,y+1,width,16,HudPanelBase); Bar(x+1,y,width-2,18,HudPanelBase);
            HudText(x+6,y+1,text,color);
        }
        private static void FloatingCaption(float mid,float y,string text,Color color,float max)
        {
            if (string.IsNullOrEmpty(text)) return;
            string fitted=FitInk(text,max-16);
            Tag(Mathf.Round(mid-(HudMeasure(fitted)+12)/2),y,fitted,color);
        }

        private void DrawBelt(float w,float h,Vector2 pointer)
        {
            var belt=BeltBounds(w,h);
            int hover=PocketUnder(belt,pointer);
            float x=belt.x, y=belt.y;
            DrawFitting("Belt",x-8,y+8);
            for (int i=0;i<BeltSlots;i++)
            {
                var p=PocketBounds(belt,i); bool lifted=hudDragged && hudPointerSlot==i;
                DrawFitting("Pocket",p.x,y);
                if (!lifted)
                {
                    HudIcon(p.x+9,y+9,ItemAt(i));
                    if (CountAt(i)>1)
                    {
                        string n=CountAt(i).ToString(); float nw=HudMeasure(n);
                        Bar(p.xMax-nw-7,y+22,nw+2,11,HudInk); HudText(p.xMax-nw-6,y+20,n,HudPaper);
                    }
                }
                Bar(p.x+3,y+4,7,8,HudInk); Bar(p.x+4,y+5,5,6,HudLeather);
                for (int bit=0;bit<15;bit++)
                    if ((PocketStamps[i] & (1<<(14-bit)))!=0) Bar(p.x+5+bit%3,y+5+bit/3,1,1,i==ActiveSlot?HudGold:HudPaper);
            }
            if (pocketHighlight>.02f && pocketFocus>=0)
            {
                float focusX=Mathf.Round(x+PocketPitch*pocketFocus);
                var highlight=(Color)HudGold; highlight.a=pocketHighlight;
                for(int side=0;side<2;side++)
                {
                    float a=focusX+side*(PocketWidth-7);
                    Bar(a,y-1,7,2,highlight); Bar(a,y+PocketWidth-1,7,2,highlight);
                    Bar(focusX+side*(PocketWidth-1),y+1,1,5,highlight);
                    Bar(focusX+side*(PocketWidth-1),y+PocketWidth-6,1,5,highlight);
                }
            }
            if (InspectingPocket && ItemAt(hudPointerSlot)!=FordItem.None)
            {
                var item=ItemAt(hudPointerSlot);
                FloatingCaption(belt.center.x,belt.y-23,ItemName(item)+" · "+ItemVerb(item),HudPaper,belt.width+88);
            }
            if (carriesWolfMark) DrawSeal(belt,pointer);
            if (hudDragged && hudPointerSlot>=0 && ItemAt(hudPointerSlot)!=FordItem.None)
            {
                float iconY=MobileTouchActive ? Mathf.Max(1,pointer.y-34) : pointer.y-10;
                HudIcon(pointer.x-10,iconY,ItemAt(hudPointerSlot));
                if (hover<0) Hover("Положить на землю",null);
            }
            else if (hover>=0)
                Hover(ItemAt(hover)==FordItem.None ? "Пустой карман" : ItemName(ItemAt(hover)),
                    ItemAt(hover)==FordItem.None ? null : ItemVerb(ItemAt(hover))+" · "+(ActiveSlot==hover ? "Нажмите, чтобы убрать" : "Нажмите, чтобы взять"));
            if (!InspectingPocket) DrawConditions(w,belt,pointer);
        }
        private void DrawSeal(Rect belt,Vector2 pointer)
        {
            var stone=new Rect(belt.x-69,belt.y+5,58,31);
            DrawFitting("Seal",stone.x,stone.y);
            for(int i=0;i<3;i++)
            {
                float x=stone.x+6+i*16, y=stone.y+4;
                float charge=Mathf.Clamp01(runeImprint-i);
                Color ink=Color.Lerp(new Color32(160,145,123,255),HudJade,charge);
                Bar(x+5,y+4,1,12,ink);
                if(i==0 || i==2) { Bar(x+6,y+8,1,1,ink);Bar(x+7,y+7,1,1,ink); Bar(x+8,y+6,1,1,ink); }
                if(i==1 || i==2) { Bar(x+4,y+11,1,1,ink);Bar(x+3,y+10,1,1,ink); Bar(x+2,y+9,1,1,ink); }
                Bar(x+2,y+20,8,1,HudRim);
                if (charge>0) Bar(x+2,y+20,Mathf.CeilToInt(8*charge),1,HudJade);
            }
            if (!stone.Contains(pointer)) return;
            string hint=runeCount==3 ? (MoonIsUp?"T   Принять облик":"Печать наполнена до темноты") :
                !wolfForm && closestCharged>=0 ? Bearing(wildMap.sites[closestCharged].Point-feet)+" · "+wildMap.sites[closestCharged].zone : null;
            Hover(wolfForm?MonsterTitle:$"{MonsterTitle} · руны {runeCount}/3",hint);
        }
        private void DrawConditions(float w,Rect belt,Vector2 pointer)
        {
            for(int i=0;i<SatchelStatusCount;i++)
            {
                SatchelStatus(i,out string label,out float left,out float duration,out FordItem icon);
                var p=MobileTouchActive
                    ? new Rect(belt.x+(i%4)*52,belt.y-28-(i/4)*27,48,24)
                    : new Rect(belt.xMax+12,belt.y+5-27*i,48,24);
                HudPanel(p); HudIcon(p.x+1,p.y+1,icon);
                HudText(p.x+22,p.y+3,Mathf.CeilToInt(left).ToString(),HudJade);
                Bar(p.x+5,p.y+20,38,1,HudRim);
                Bar(p.x+5,p.y+20,Mathf.Ceil(38*Mathf.Clamp01(left/Mathf.Max(.01f,duration))),1,HudJade);
                if (p.Contains(pointer)) Hover(label,Mathf.CeilToInt(left)+" секунд");
            }
        }
        private static void KeyCap(float center,float y,string key)
        {
            if (MobileTouchActive) return;
            bool space=key=="Space";
            float width=space ? 18 : Mathf.Max(12,HudMeasure(key)+5);
            float x=Mathf.Round(center-width/2);
            Bar(x+1,y,width-2,13,HudInk); Bar(x,y+1,width,10,HudInk);
            Bar(x+1,y+12,width-2,1,HudRim);
            if (space)
            {
                Bar(x+3,y+5,1,4,HudPaper); Bar(x+14,y+5,1,4,HudPaper); Bar(x+3,y+8,12,1,HudPaper);
            }
            else HudCenter(center,y-1,key,HudPaper);
        }
        private void Hover(string title,string description) { tipName=title; tipDescription=description; }
        private void DrawHoverNote(float w,float h,Vector2 pointer)
        {
            if (MobileTouchActive) return;
            if (string.IsNullOrEmpty(tipName)) return;
            float span=Mathf.Min(w-16,Mathf.Max(HudMeasure(tipName),HudMeasure(tipDescription))+18);
            float tall=string.IsNullOrEmpty(tipDescription)?23:41;
            float x=Mathf.Round(Mathf.Clamp(pointer.x-span/2,8,w-8-span));
            float y=pointer.y>h/2?pointer.y-tall-12:pointer.y+17;
            if (councilPhase==CouncilPhase.Voting)
            {
                var tray=CouncilTray(w,h,CouncilSeats.Count);
                if (tray.Contains(pointer)) y=Mathf.Max(2,tray.y-tall-3);
            }
            HudPanel(new Rect(x,Mathf.Round(y),span,tall));
            HudText(x+8,y+4,FitInk(tipName,span-15),HudPaper);
            HudText(x+8,y+21,FitInk(tipDescription,span-15),HudMuted);
        }
        private int CollectVillageActions()
        {
            int count=0;
            void Offer(string key,string art,string title)
            {
                if (count<hearthActions.Length-2) hearthActions[count++]=new HearthAction(key,art,title);
            }
            var item=ItemAt(ActiveSlot);
            if (ResidentCanAct(localResident))
            {
                var loose=NearestLooseItem();
                if (CanPocketNearest(loose)) Offer("Z",GearName(loose.kind),"Поднять · "+ItemName(loose.kind));
                if (CraftNear && !CraftOnCooldown && !wolfForm) Offer("G",FaceFittings[profession],CraftTitle);
                if (VillageJobNear) Offer("M","Book",VillageJobPrompt);
                if (item!=FordItem.None && !wolfForm)
                {
                    bool targeted=UseRadius(item)>0;
                    var focus=Owner(localResident).focus;
                    if (CanUseHeldItemNow)
                    {
                        var label = focus == null && item == FordItem.Bandage ? "Перевязать себя" :
                            ItemVerb(item) + (targeted && focus != null ? " · " + TradespersonName(focus) : "");
                        Offer("X",GearName(item),label);
                    }
                    if (CanCycleItemTarget) Offer("V","Focus","Сменить цель");
                }
                if (NearbyMarket() is MarketKeeper keeper) Offer("Enter","Trade",keeper.name);
                if (NearbySalvage() >= 0) Offer("F5","Salvage","Перебрать утиль");
                if (CouncilCanRing) Offer("C","CouncilBell","Созвать сход у костра");
                if (nearestTorch!=null) Offer("F","Flame",nearestTorch.lit?"Потушить факел":"Зажечь факел");
                if (carriesWolfMark && !wolfForm && nearbyStone>=0 && runeCount<3) Offer("Space","Rune","Снять руну");
                if (carriesWolfMark && !wolfForm && runeCount==3 && MoonIsUp) Offer("T","Face6",vampireNight?"Принять облик вампира":"Принять облик оборотня");
                if (VampireForm && RoostAt(feet) is int from && from>=0 && Owner(localResident).flightReady<=Time.timeSinceLevelLoad)
                {
                    Offer("V","Focus","Выбрать место посадки");
                    Offer("X","BatFlight","Перелёт стаей");
                }
                if (WolfPreyNear()!=null) Offer("Space","Fang","Напасть вблизи");
                var wounded = HurtVillagerNear();
                if (wounded!=null) Offer("R","Bandage",wounded == localResident ? "Перевязать себя" : "Перевязать раненого");
            }
            return count;
        }
        private void DrawVillageActions(float w,float h,Vector2 pointer)
        {
            int count=MobileTouchActive ? 0 : CollectVillageActions();
            float y=BeltBounds(w,h).y-32, left=Mathf.Round((w-count*37)/2);
            for (int i=0;i<count;i++)
            {
                var act=hearthActions[i]; float x=left+i*37;
                HudPanel(new Rect(x+1,y+1,32,23));
                if (act.art.StartsWith("Face",StringComparison.Ordinal))
                {
                    var face=fittings[act.art]; float fw=fittingsInk.width,fh=fittingsInk.height;
                    // The stamped tool on each portrait also identifies its worksite.
                    GUI.DrawTextureWithTexCoords(new Rect(x+7,y+3,20,19),fittingsInk,
                        new Rect((face.x+27)/fw,1-(face.y+37)/fh,21/fw,21/fh));
                }
                else if (act.art=="CouncilBell") DrawCouncilStamp(1,x+7,y+2);
                else if (act.art=="BatFlight") DrawBatStamp(x+18,y+13,HudPaper);
                else DrawFitting(act.art,x+7,y+2);
                KeyCap(x+28,y+14,act.key);
                if (new Rect(x,y,36,29).Contains(pointer)) Hover(act.title,act.key=="Space"?"Пробел":act.key);
            }
            string recent=CraftNotice ?? (Time.timeSinceLevelLoad<messageUntil ? runeMessage : null);
            // Result notes are momentary. Ongoing instructions live beside their own illustrated controls.
            if (!string.IsNullOrEmpty(recent))
            {
                float noteY=y-19;
                if (MobileTouchActive) noteY-=27*Mathf.Max(0,Mathf.CeilToInt(SatchelStatusCount/4f)-1);
                FloatingCaption(w/2,noteY,recent,HudGold,w-24);
            }
        }
        private static Rect HelpCloseRect(Rect p) => new(p.xMax-43,p.y+(MobileTouchActive?7:10),34,MobileTouchActive?34:21);
        private static Rect GuideChartButton(Rect p) => new(p.x+17,p.yMax-29,p.width/2-34,21);
        private static Rect LeafTab(Rect p,int i) => new(p.x+p.width/2+10+i*55,p.y+13,53,MobileTouchActive?32:21);
        private static readonly Color32 FolioPaper = new(204,178,140,255), FolioInk = new(63,46,47,255), FolioRust = new(119,72,56,255);
        private void DrawHearthGuide(float w,float h,Vector2 pointer)
        {
            HudFill(new Rect(0,0,w,h),new Color32(26,22,28,140));
            var p=HelpWindow(w,h); float spine=Mathf.Floor(p.center.x);
            HudPanel(p);
            Bar(p.x+6,p.y+5,p.width-12,p.height-12,FolioPaper);
            Bar(p.x+6,p.y+6,p.width-12,1,HudPaper); Bar(p.x+7,p.yMax-9,p.width-14,1,FolioRule);
            Bar(spine-3,p.y+5,6,p.height-12,new Color32(171,139,109,255));
            Bar(spine-1,p.y+4,2,p.height-10,new Color32(118,89,71,255));
            DrawFitting(FaceFittings[wolfForm?6:profession],p.x+16,p.y+13);
            HudText(p.x+72,p.y+20,wolfForm?MonsterTitle:CraftRole,FolioInk);
            HudText(p.x+72,p.y+36,"Книга дозора",FolioRust);
            Bar(p.x+17,p.y+63,p.width/2-34,1,FolioRule);
            HudText(p.x+17,p.y+75,CraftTitle,FolioInk);
            HudText(p.x+17,p.y+96,CraftDestination,FolioRust);
            string direction=Bearing(CraftWaypoint-feet);
            HudText(p.x+17,p.y+115,"На компасе · "+direction,FolioInk);
            HudText(p.x+17,p.y+144,carriesWolfMark?$"Руны   {runeCount}/3":DayCaption(),FolioInk);
            float maxLeft=p.width/2-32;
            if (WatchRunning || WatchFinished)
            {
                HudText(p.x+17,p.y+171,FitInk(WatchCaption,maxLeft),FolioRust);
                DrawWrapped(p.x+17,p.y+190,WatchObjective,maxLeft,FolioInk);
            }
            else DrawWrapped(p.x+17,p.y+171,MobileTouchActive ? "У верстака коснитесь знака ремесла." : "G у места работы открывает ремесло.",maxLeft,FolioInk);
            DrawChartButton(GuideChartButton(p), MobileTouchActive ? "Карта деревни" : "F6 · Карта деревни", pointer);
            string[] pages={"Основы","Вещи","Дозор"};
            for (int i=0;i<3;i++)
            {
                var t=LeafTab(p,i);
                if (guideLeaf==i) {Bar(t.x,t.y,t.width,t.height,FolioRust); HudCenter(t.center.x,t.y+3,pages[i],HudPaper);}
                else HudCenter(t.center.x,t.y+3,pages[i],FolioInk);
            }
            var close=HelpCloseRect(p); HudText(close.x+5,close.y+5,MobileTouchActive ? "×" : "Esc",FolioRust);
            float textX=spine+16, y=p.y+50;
            void Row(string key,string verb)
            {
                HudText(textX,y,key,FolioRust); HudText(textX,y+15,verb,FolioInk); y+=37;
            }
            if (MobileTouchActive)
            {
                if (guideLeaf==0)
                {
                    Row("Круг слева","Вести путника");
                    Row("Стрелки справа","Повернуть карту");
                    Row("Знаки справа","Действия рядом с путником");
                    Row("Золотая метка","Путь к месту работы");
                    Row("Колокол","Сход с 14:53 до 18:00");
                }
                else if (guideLeaf==1)
                {
                    Row("Коснуться кармана","Достать или убрать вещь");
                    Row("Задержать палец","Осмотреть вещь");
                    Row("Перетянуть вещь","Переложить в другой карман");
                    Row("Тянуть за край сумки","Оставить вещь на земле");
                    Row("Знак руки","Подобрать вещь рядом");
                }
                else
                {
                    Row("Сеть","Создать комнату или войти");
                    Row("Код комнаты","Коснуться и скопировать");
                    Row("Костёр","Коснуться строки для реплики");
                    Row("Белый камень","Воздержаться от голоса");
                    Row("Печать","Подтвердить свой голос");
                }
                return;
            }
            void KeyRow(string art, string keys, string action)
            {
                DrawFitting(art,textX,y+3);
                float x=textX+26;
                foreach (string key in keys.Split('|'))
                {
                    float width=Mathf.Max(12,HudMeasure(key)+5);
                    KeyCap(x+width/2,y,key);
                    x+=width+4;
                }
                HudText(textX+26,y+13,FitInk(action,p.xMax-textX-42),FolioInk);
                y+=28;
            }
            if (guideLeaf==0)
            {
                KeyRow("Focus","W|A|S|D","Движение · или стрелками");
                KeyRow("Focus","Q|E|Колесо","Поворот · масштаб");
                KeyRow("Hand","M","Текущий шаг поручения");
                KeyRow("Hand","G","Работа в мастерской");
                KeyRow("Trade","Enter","Открыть лавку у прилавка");
                KeyRow("Focus","F6","Карта деревни и метки");
                KeyRow("Hand","Tab","Выбрать ремесло в лобби");
            }
            else if (guideLeaf==1)
            {
                KeyRow("Hand","1–5","Взять или убрать предмет");
                KeyRow("Hand","Z|B","Поднять · бросить предмет");
                KeyRow("Focus","V|X","Выбрать цель · применить");
                KeyRow("Bandage","R","Перевязать раненого");
                KeyRow("Flame","F","Зажечь или потушить факел");
                KeyRow("Salvage","F5","Осмотреть ближайший тайник");
            }
            else
            {
                KeyRow("Hand","Shift + Enter|Tab","Открыть речь · сменить голос");
                KeyRow("Focus","C","Созвать сход у звонницы");
                KeyRow("Hand","1–9|0|Enter","Выбор · воздержаться · голос");
                KeyRow("Rune","Пробел","Руна · удар в облике");
                KeyRow("Fang","T","Облик ночью с 3 рунами");
                KeyRow("Focus","F2","Сменить героя или обзор");
                KeyRow("Focus","F4","Открыть список комнат");
            }
        }
        private static readonly Color32 FolioRule = new(158,119,86,255);
        private static void DrawWrapped(float x,float y,string text,float max,Color color)
        {
            string line="";
            foreach (string word in (text??"").Split(' '))
            {
                string candidate=line.Length==0?word:line+" "+word;
                if (line.Length>0 && HudMeasure(candidate)>max) { HudText(x,y,line,color);y+=15;line=word; }
                else line=candidate;
            }
            HudText(x,y,line,color);
        }
    }
}
