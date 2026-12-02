using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private sealed class Worksite
        {
            public int trade, orders, flour;
            public Vector2 door;
            public float ready;
        }

        // Entries follow the six resident drawings in Professions; the curse is independent of a trade.
        private static readonly string[] TradeNames = { "Фонарщик", "Пекарь", "Травница", "Мельник", "Звонарь", "Плотник" };
        private static readonly string[] Workshops = { "OilHouse", "Bakehouse", "HerbCottage", "Watermill", "Belfry", "Carpentry" };
        private static readonly string[] TradePlaces = { "Масляный двор", "Пекарня", "Дом травницы", "Водяная мельница", "Звонница", "Плотницкий двор" };
        private static readonly string[] WorkTitles = { "Мера на фитиль", "Печать на каравае", "Сбор в ступке", "Держать воду", "Перезвон дозора", "Ласточкин хвост" };
        private static readonly string[] Instructions = {
            "Придержи кран и отпусти у латунной метки.",
            "Веди нож от точки по меткам на образце.",
            "Растолки сбор в пропорциях с бирки.",
            "Держи затвор в полосе течения, иначе помол убывает.",
            "Послушай звон и повтори на трёх верёвках.",
            "Сдвигай гребёнку, пока шипы не войдут в гнёзда."
        };
        private static readonly string[] HerbNames = { "Полынь", "Рябина", "Дягиль" };
        private readonly List<Worksite> worksites = new();
        private readonly System.Random workRandom = new();
        private Worksite workTarget, bench;
        private Vector2 bridgePivot;
        private SpriteRenderer bridgeArt, bellArt;
        private bool bridgeMended;
        private readonly List<(int index, byte passage)> bridgeTrail = new();
        private float craftTime, noticeUntil, bellUntil;
        private string workNotice, workHint;
        private float workAge, measure, oilMark, millGate, grist, replayFrom;
        private const float MillStep = 1f/120, MillBandHalf = .11f;
        private float millSeed, millHandle;
        private int millTick;
        private int stage, choice, cutCount, sounded, cutLength;
        private bool pouring, timberBow, workHelp;
        private float hintUntil;
        private int lastBell;
        private float struckAt;
        private readonly int[] pattern = new int[6], cut = new int[6], herbWanted = new int[3], herbIn = new int[3], mortise = new int[4];
        private AudioSource chimes;
        private readonly AudioClip[] tones = new AudioClip[3];
        private AudioClip councilToll;
        private int councilStroke = -1;

        private bool CraftOpen => bench != null;
        private bool CraftNear => workTarget != null && !wolfForm && !ChangingShape && !CraftOnCooldown && (feet-workTarget.door).sqrMagnitude <= 26*26;
        private bool CraftConsumesInput { get; set; }
        private bool CraftOnCooldown => workTarget != null && workTarget.ready > craftTime;
        private string CraftRole => TradeNames[profession];
        private string CraftTitle => WorkTitles[profession];
        private string CraftDestination => TradePlaces[profession];
        private Vector2 CraftWaypoint => workTarget?.door ?? feet;
        private string CraftNotice => craftTime < noticeUntil ? workNotice : null;

        private void PrepareCrafts()
        {
            foreach (var entry in map.objects)
            {
                if (entry.asset == "RepairBridge") bridgePivot = new Vector2(entry.x, entry.y + 1);
                int trade = Array.IndexOf(Workshops, entry.asset);
                if (trade < 0) continue;
                // The hare graph contains only cells reachable from the square, including the ferry bank.
                var sill = new Vector2(entry.x, entry.y + 8);
                int node = Node(sill);
                float best = float.PositiveInfinity;
                Vector2 door = sill;
                int span = Mathf.CeilToInt(52f / wildMap.step);
                for (int y=-span; y<=span; y++)
                    for (int x=-span; x<=span; x++)
                    {
                        int cx = node % trailWidth + x, cy = node / trailWidth + y;
                        if (!OpenNode(cx,cy)) continue;
                        var spot = TrailPoint(cx + cy * trailWidth);
                        float distance = (spot-sill).sqrMagnitude;
                        if (distance >= best || !CanStand(spot)) continue;
                        best = distance;
                        door = spot;
                    }
                if (float.IsInfinity(best)) throw new InvalidOperationException("Cannot approach " + entry.asset + " at " + sill);
                worksites.Add(new Worksite { trade = trade, door = door });
            }
            bridgeArt = renderedVillage.Find("RepairBridge").GetComponent<SpriteRenderer>();
            bellArt = renderedVillage.Find("Belfry").GetComponent<SpriteRenderer>();
            // Both drawings are controlled by the crafts. The map's ambient clips would
            // otherwise restore the intact planks as soon as someone approached the bridge.
            moving.RemoveAll(item => item.renderer == bellArt || item.renderer == bridgeArt);
            SetDrawing(bridgeArt, library["RepairBridge"].Find("Broken").frames[0]);
            // Wolf patrols and fleeing hares use the same broken crossing as the controllable villagers.
            for (int n=0; n<trail.Length; n++)
            {
                if (trail[n]==0 || !CraftBridgeGap(TrailPoint(n))) continue;
                bridgeTrail.Add((n,trail[n]));
                trail[n]=0;
            }
            SetDrawing(bellArt, library["Belfry"].Find("Still").frames[0]);
            councilToll = Resources.Load<AudioClip>("FordFlat/Hearth/CouncilToll");
            FindWorksite(0);
        }

        private bool CraftBridgeGap(Vector2 at) => bridgeArt && !bridgeMended &&
            Mathf.Abs(at.x - bridgePivot.x) < 21 && at.y >= bridgePivot.y-47 && at.y <= bridgePivot.y-6;

        private void FindWorksite(float time)
        {
            workTarget = null;
            float closest = float.PositiveInfinity;
            foreach (var site in worksites)
            {
                if (site.trade != profession) continue;
                // Ready doors win, otherwise guide the resident to the nearest resting workshop.
                float score = (site.door-feet).sqrMagnitude + (site.ready > time ? 1e8f : 0);
                if (score >= closest) continue;
                closest = score;
                workTarget = site;
            }
        }

        private bool CraftBellSignal(out Vector2 point, out string label)
        {
            point = default; label = null;
            if (bellUntil <= craftTime) return false;
            if (WoundedVillagerNear(feet, out point)) { label = "Раненый"; return true; }
            float best = float.PositiveInfinity;
            foreach (var index in solidAltars)
            {
                if (stones[index].phase != StonePhase.Charged) continue;
                var site = wildMap.sites[index].Point;
                float dist = (site-feet).sqrMagnitude;
                if (dist >= best) continue;
                best = dist;
                point = site;
            }
            if (float.IsInfinity(best)) return false;
            label = "Рунный камень";
            return true;
        }

        private void UpdateCrafts(float time, float dt, Keyboard keys)
        {
            craftTime = time;
            DrawBelfry(time);
            CraftConsumesInput = CraftOpen;
            if (!CraftOpen)
            {
                FindWorksite(time);
                if (CraftNear && keys?.gKey.wasPressedThisFrame == true)
                {
                    BeginWork(workTarget);
                    CraftConsumesInput = true;
                }
                return;
            }
            int toolButton = Mouse.current?.leftButton.wasPressedThisFrame == true ? WorkPanelButton() : 0;
            if (keys == null || wolfForm || ChangingShape || profession != bench.trade ||
                (feet-bench.door).sqrMagnitude > 32*32 || keys.escapeKey.wasPressedThisFrame || toolButton==2)
            {
                bench = null;
                return;
            }
            if (keys.hKey.wasPressedThisFrame || toolButton==1) workHelp = !workHelp;
            if (workHelp) return;
            if (action == null) { action = CurrentBody.Find("Work"); actionStart = time; }
            workAge += dt;
            if (workAge>=hintUntil) workHint=null;
            int left = keys.aKey.wasPressedThisFrame || keys.leftArrowKey.wasPressedThisFrame ? 1 : 0;
            int right = keys.dKey.wasPressedThisFrame || keys.rightArrowKey.wasPressedThisFrame ? 1 : 0;
            bool press = keys.spaceKey.wasPressedThisFrame;
            switch (bench.trade)
            {
                case 0:
                    if (keys.spaceKey.isPressed)
                    {
                        pouring = true;
                        measure = Mathf.Clamp01(measure + dt * (.39f+.06f*Mathf.Sin(workAge*2)));
                    }
                    else if (pouring)
                    {
                        pouring = false;
                        if (Mathf.Abs(measure-oilMark) <= .09f)
                        {
                            if (++stage == 2) { FinishWork(); break; }
                            oilMark = oilMark < .55f ? .76f : .35f;
                            ShowWorkHint("Второй фитиль");
                        }
                        else ShowWorkHint(measure < oilMark ? "Не до метки" : "Перелив");
                        measure = 0;
                    }
                    break;
                case 1:
                    if (keys.backspaceKey.wasPressedThisFrame && cutCount>1) { cutCount--; workHint = null; break; }
                    int up = keys.wKey.wasPressedThisFrame || keys.upArrowKey.wasPressedThisFrame ? 1 : 0;
                    int down = keys.sKey.wasPressedThisFrame || keys.downArrowKey.wasPressedThisFrame ? 1 : 0;
                    if (left+right+up+down != 1) break;
                    int last = cut[cutCount-1];
                    int nx = last%3 + right-left, ny = last/3 + down-up;
                    if (nx is <0 or >2 || ny is <0 or >2) break;
                    int next = ny*3+nx;
                    if (next != pattern[cutCount]) { ShowWorkHint("Сверь надрез"); break; }
                    cut[cutCount++] = next;
                    workHint = null;
                    if (cutCount == cutLength) FinishWork();
                    break;
                case 2:
                    choice = (choice+right-left+3)%3;
                    if (keys.backspaceKey.wasPressedThisFrame) herbIn[choice] = Mathf.Max(0,herbIn[choice]-1);
                    if (!press) break;
                    herbIn[choice] = Mathf.Min(4,herbIn[choice]+1);
                    ShowWorkHint(herbIn[choice] > herbWanted[choice] ? "Лишняя щепоть" : null);
                    if (herbIn[0]==herbWanted[0] && herbIn[1]==herbWanted[1] && herbIn[2]==herbWanted[2]) FinishWork();
                    break;
                case 3:
                    float lever = (keys.dKey.isPressed || keys.rightArrowKey.isPressed ? 1 : 0) -
                                  (keys.aKey.isPressed || keys.leftArrowKey.isPressed ? 1 : 0);
                    AdvanceSluice(lever,workAge);
                    if (grist >= 1) FinishWork();
                    break;
                case 4:
                    if (press) { StartPeal(); break; }
                    int lit = ListeningNote;
                    if (lit >= 0 && lit != sounded) { PlayChime(pattern[lit]); sounded = lit; }
                    if (workAge-replayFrom < cutLength*.58f+.2f) break;
                    int note = left!=0 ? 0 : keys.sKey.wasPressedThisFrame || keys.downArrowKey.wasPressedThisFrame ? 1 : right!=0 ? 2 : -1;
                    if (note < 0) break;
                    PlayChime(note);
                    lastBell=note; struckAt=workAge;
                    if (pattern[stage] != note) { StartPeal(); ShowWorkHint("Слушай снова"); break; }
                    stage++;
                    workHint = null;
                    if (stage == cutLength) FinishWork();
                    break;
                case 5:
                    if (keys.qKey.wasPressedThisFrame || keys.eKey.wasPressedThisFrame) timberBow = !timberBow;
                    choice = (choice+right-left+4)%4;
                    if (!press) break;
                    if (choice != pattern[stage]) { ShowWorkHint("Шипы упираются"); break; }
                    if (++stage == 2) { FinishWork(); break; }
                    choice = (pattern[stage]+1+workRandom.Next(3))%4;
                    ShowWorkHint("Вторая вязка");
                    break;
            }
        }

        private void ShowWorkHint(string message) { workHint=message; hintUntil=workAge+1.65f; }

        // The handle sets the mean opening; irregular water pressure rocks the slats around it.
        // Sample the same water and award the same time in band regardless of the display frame rate.
        private float MillStream => MillStreamAt(millTick*MillStep);
        private bool MillInBand => Mathf.Abs(millGate-MillStream) <= MillBandHalf;
        private float MillStreamAt(float t) => .5f + .21f*Mathf.Sin(t*.86f+millSeed*.27f) + .09f*Mathf.Sin(t*1.57f+millSeed);
        private float MillSwayAt(float t) => .072f*Mathf.Sin(2.05f*t+millSeed) +
            .18f*(Mathf.PerlinNoise(millSeed,t*.82f)-.5f);

        private void AdvanceSluice(float lever, float elapsed)
        {
            int limit = Mathf.FloorToInt(elapsed / MillStep);
            while (millTick < limit && grist < 1)
            {
                float t = ++millTick * MillStep;
                float millSway = MillSwayAt(t);
                // Clip the handle travel too so pressure never winds up against either stop.
                millHandle = Mathf.Clamp(millHandle + lever*.73f*MillStep,-millSway,1-millSway);
                millGate = Mathf.Clamp01(millHandle + millSway);
                bool aligned = Mathf.Abs(millGate-MillStreamAt(t)) <= MillBandHalf;
                grist = Mathf.Clamp01(grist + MillStep*(aligned ? .23f : -.145f));
            }
        }
        private int ListeningNote
        {
            get
            {
                float note = (workAge-replayFrom)/.58f;
                int i = Mathf.FloorToInt(note);
                return i>=0 && i<cutLength && note-i<.76f ? i : -1;
            }
        }
        private void StartPeal() { replayFrom = workAge; stage = 0; sounded = -1; }

        private void BeginWork(Worksite site)
        {
            bench = site;
            workHelp = false;
            stage = choice = 0;
            workAge = measure = grist = 0;
            workHint = null;
            pouring = false;
            float fraction = (float)workRandom.NextDouble();
            oilMark = .33f + .4f*fraction;
            struckAt = -10;
            timberBow = site.orders%2==1;
            switch (site.trade)
            {
                case 1:
                    // A random self-avoiding cut. If it curls into a corner, a shorter stamp is still valid.
                    do
                    {
                        cut[0] = pattern[0] = workRandom.Next(9);
                        cutLength = cutCount = 1;
                        while (cutLength < 6)
                        {
                            int prev = pattern[cutLength-1], selected = -1, count = 0;
                            for (int i=0; i<9; i++)
                            {
                                if (Mathf.Abs(i%3-prev%3)+Mathf.Abs(i/3-prev/3)!=1 || Array.IndexOf(pattern,i,0,cutLength)>=0) continue;
                                if (workRandom.Next(++count)==0) selected=i;
                            }
                            if (selected<0) break;
                            pattern[cutLength++] = selected;
                        }
                    } while (cutLength<4);
                    break;
                case 2:
                    for (int i=0; i<3; i++) { herbWanted[i] = 1+workRandom.Next(3); herbIn[i]=0; }
                    break;
                case 3:
                    millTick = 0;
                    millSeed = (float)workRandom.NextDouble()*512;
                    millGate = .20f;
                    millHandle = millGate-MillSwayAt(0);
                    break;
                case 4:
                    cutLength = 3+site.orders%2;
                    for (int i=0; i<cutLength; i++)
                        pattern[i] = i==0 ? workRandom.Next(3) : (pattern[i-1]+1+workRandom.Next(2))%3;
                    StartPeal();
                    break;
                case 5:
                    // Four unique depths ensure exactly one fit for each tenon.
                    for (int i=0; i<4; i++) mortise[i]=i+1;
                    for (int i=3; i>0; i--) { int j = workRandom.Next(i+1); (mortise[i],mortise[j])=(mortise[j],mortise[i]); }
                    pattern[0] = workRandom.Next(4);
                    pattern[1] = (pattern[0]+1+workRandom.Next(3))%4;
                    choice = (pattern[0]+1+workRandom.Next(3))%4;
                    break;
            }
        }

        private void FinishWork()
        {
            var site = bench;
            bench = null;
            site.orders++;
            site.ready = craftTime + 32;
            switch (site.trade)
            {
                case 0:
                    Fixture fire = null;
                    float best = float.PositiveInfinity;
                    foreach (var f in torches)
                    {
                        float distance = (site.door-(Vector2)f.position).sqrMagnitude;
                        if (f.lit || distance>=best) continue;
                        fire = f; best = distance;
                    }
                    if (fire != null) SetTorchLit(fire,true);
                    AwardItem(FordItem.Oil,2);
                    workNotice = fire == null ? "Все огни горят. Масло готово." : "Дозорный факел зажжён. Масло готово.";
                    break;
                case 1:
                    int loaves = 2;
                    if (site.flour>0) { site.flour--; loaves++; }
                    else if (ItemCount(FordItem.Flour)>0) { TakeItem(FordItem.Flour,1); loaves++; }
                    AwardItem(FordItem.Bread,loaves-1);
                    SpawnItem(FordItem.Bread,1,site.door);
                    workNotice = loaves>2 ? "Мука мельника дала лишний каравай." : "Один каравай оставлен у пекарни.";
                    break;
                case 2:
                    AwardItem(FordItem.Bandage,1);
                    AwardItem(FordItem.WispSalt,1);
                    SpawnItem(FordItem.Bandage,1,site.door);
                    workNotice = "У дома оставлена перевязь. Соль готова.";
                    break;
                case 3:
                    // The public delivery goes to the nearest actual bakehouse with room for another sack.
                    Worksite oven = null;
                    float near = float.PositiveInfinity;
                    foreach (var other in worksites)
                    {
                        float dist = (other.door-site.door).sqrMagnitude;
                        if (other.trade!=1 || other.flour>=3 || dist>=near) continue;
                        oven = other; near = dist;
                    }
                    if (oven!=null) oven.flour++;
                    else SpawnItem(FordItem.Flour,1,site.door);
                    AwardItem(FordItem.Flour,2);
                    workNotice = oven!=null ? "Мука доставлена в пекарню." : "Амбары полны. Мука у мельницы.";
                    break;
                case 4:
                    bellUntil = craftTime+40;
                    foreach (var a in fauna) if ((a.at-site.door).sqrMagnitude < 180*180) a.depart=craftTime;
                    AwardItem(FordItem.WispSalt,1);
                    workNotice = "Дозор указывает на раненых и руны.";
                    break;
                case 5:
                    bool repaired = !bridgeMended;
                    if (repaired)
                    {
                        bridgeMended = true;
                        foreach (var cell in bridgeTrail) trail[cell.index]=cell.passage;
                        SetDrawing(bridgeArt,library["RepairBridge"].Find("Repaired").frames[0]);
                    }
                    if (!timberBow) AwardItem(FordItem.Snare,1);
                    else { AwardItem(FordItem.Crossbow,1); AwardItem(FordItem.Bolt,3); }
                    workNotice = (repaired ? "Мост открыт. " : "") + (timberBow ? "Готовы арбалет и три болта." : "Силки готовы к установке.");
                    break;
            }
            noticeUntil = craftTime+5.5f;
            RecordWatchCraft();
            FindWorksite(craftTime);
        }

        private void DrawBelfry(float time)
        {
            if (!bellArt) return;
            var bell = library["Belfry"];
            var swing = bell.Find("Ring");
            float age = time - (bellUntil - 40);
            bool rings = bellUntil > 0 && age < swing.length * 3;
            if (councilPhase == CouncilPhase.Ringing)
            {
                age = CouncilElapsed;
                rings = true;
                var work = councilCaller?.role.Find("Work");
                if (work != null)
                {
                    SetDrawing(councilCaller.figure, work.At(age));
                    PoseFigure(councilCaller.figure, councilCaller.at);
                    var hand = Owner(councilCaller).hand;
                    if (hand) hand.enabled = false;
                }
                // Strike as the bronze reaches the side of its swing. Keep the decay across the cut to the clearing.
                int stroke = Mathf.FloorToInt((age - swing.times[1]) / swing.length);
                if (stroke >= 0 && stroke != councilStroke)
                {
                    councilStroke = stroke;
                    if (councilToll) BellAudio().PlayOneShot(councilToll, 1.75f);
                }
            }
            else councilStroke = -1;
            SetDrawing(bellArt, rings ? swing.At(age) : bell.Find("Still").frames[0]);
        }

        private AudioSource BellAudio()
        {
            if (chimes) return chimes;
            chimes = gameObject.AddComponent<AudioSource>();
            chimes.playOnAwake = false;
            chimes.volume = .26f;
            return chimes;
        }

        private void PlayChime(int which)
        {
            if (!tones[which])
            {
                const int rate = 22050;
                float fundamental = which==0 ? 220 : which==1 ? 277.18f : 329.63f;
                var pcm = new float[rate];
                for (int i=0;i<pcm.Length;i++)
                {
                    float t=(float)i/rate, phase=2*Mathf.PI*fundamental*t;
                    float attack=Mathf.Min(1,t*160);
                    pcm[i]=attack * (.46f*Mathf.Exp(-4.8f*t)*Mathf.Sin(phase)+
                        .20f*Mathf.Exp(-7*t)*Mathf.Sin(phase*2.41f)+.08f*Mathf.Exp(-12*t)*Mathf.Sin(phase*4.06f));
                }
                tones[which]=AudioClip.Create("Колокол "+(which+1),pcm.Length,1,rate,false);
                tones[which].SetData(pcm,0);
            }
            BellAudio().PlayOneShot(tones[which]);
        }

        private void DisposeCrafts()
        {
            foreach (var tone in tones) if (tone) Destroy(tone);
        }
    }
}
