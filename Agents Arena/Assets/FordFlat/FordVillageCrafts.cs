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
        private readonly System.Random ordinaryWorkRandom = new();
        private System.Random workRandom => study?.Get(Draw.Workshop, netActingPeer) ?? ordinaryWorkRandom;
        private Worksite workTarget;
        private Vector2 bridgePivot;
        private SpriteRenderer bridgeArt, bellArt;
        private bool bridgeMended;
        private readonly List<(int index, byte passage)> bridgeTrail = new();
        private float craftTime, bellUntil;
        private const float MillStep = 1f/120, MillBandHalf = .11f;
        private WorkProgress work = new();
        private sealed class WorkProgress
        {
            public Worksite bench;
            public float noticeUntil, workAge, measure, oilMark, millGate, grist, replayFrom;
            public float millSeed, millHandle, hintUntil, struckAt;
            public int millTick, stage, choice, cutCount, sounded, cutLength, lastBell;
            public bool pouring, timberBow, workHelp;
            public string workNotice, workHint;
            public readonly int[] pattern = new int[6], cut = new int[6], herbWanted = new int[3], herbIn = new int[3], mortise = new int[4];
        }
        private AudioSource chimes;
        private readonly AudioClip[] tones = new AudioClip[3];
        private AudioClip councilToll;
        private int councilStroke = -1;

        private bool CraftOpen => work.bench != null;
        private bool CraftNear => workTarget != null && !wolfForm && !ChangingShape && !CraftOnCooldown && (feet-workTarget.door).sqrMagnitude <= 26*26;
        private bool CraftConsumesInput { get; set; }
        private bool CraftOnCooldown => workTarget != null && workTarget.ready > craftTime;
        private string CraftRole => TradeNames[profession];
        private string CraftTitle => WorkTitles[profession];
        private string CraftDestination => TradePlaces[profession];
        private Vector2 CraftWaypoint => workTarget?.door ?? feet;
        private string CraftNotice => craftTime < work.noticeUntil ? work.workNotice : null;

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

        private byte netBellClue;
        private Vector2 netBellPoint;
        private bool netBellKnown;
        private bool CraftBellSignal(out Vector2 point, out string label)
        {
            byte clue;
            if(NetGuest && netBellKnown) { point=netBellPoint; clue=bellUntil>craftTime ? netBellClue : (byte)0; }
            else clue=FindCraftBellClue(feet,out point);
            label=clue==1 ? "Раненый" : clue==2 ? "Рунный камень" : null;
            return clue!=0;
        }

        private byte FindCraftBellClue(Vector2 origin,out Vector2 point)
        {
            point=default;
            if (bellUntil <= craftTime) return 0;
            if (WoundedVillagerNear(origin, out point)) return 1;
            float best = float.PositiveInfinity;
            foreach (var index in solidAltars)
            {
                if (stones[index].phase != StonePhase.Charged) continue;
                var site = wildMap.sites[index].Point;
                float dist = (site-origin).sqrMagnitude;
                if (dist >= best) continue;
                best = dist;
                point = site;
            }
            return float.IsInfinity(best) ? (byte)0 : (byte)2;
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
            if (keys == null || wolfForm || ChangingShape || profession != work.bench.trade ||
                (feet-work.bench.door).sqrMagnitude > 32*32 || keys.escapeKey.wasPressedThisFrame || toolButton==2)
            {
                work.bench = null;
                return;
            }
            if (keys.hKey.wasPressedThisFrame || toolButton==1) work.workHelp = !work.workHelp;
            StepWork(dt, ReadCraftButtons(keys), ReadCraftHeld(keys));
        }

        [Flags] private enum CraftButtons : byte { Left=1, Right=2, Up=4, Down=8, Press=16, Undo=32, Turn=64 }
        [Flags] private enum CraftHeld : byte { Left=1, Right=2, Pour=4 }

        private static CraftButtons ReadCraftButtons(Keyboard k)
        {
            CraftButtons v=0;
            if (k.aKey.wasPressedThisFrame || k.leftArrowKey.wasPressedThisFrame) v|=CraftButtons.Left;
            if (k.dKey.wasPressedThisFrame || k.rightArrowKey.wasPressedThisFrame) v|=CraftButtons.Right;
            if (k.wKey.wasPressedThisFrame || k.upArrowKey.wasPressedThisFrame) v|=CraftButtons.Up;
            if (k.sKey.wasPressedThisFrame || k.downArrowKey.wasPressedThisFrame) v|=CraftButtons.Down;
            if (k.spaceKey.wasPressedThisFrame) v|=CraftButtons.Press;
            if (k.backspaceKey.wasPressedThisFrame) v|=CraftButtons.Undo;
            if (k.qKey.wasPressedThisFrame || k.eKey.wasPressedThisFrame) v|=CraftButtons.Turn;
            return v;
        }

        private static CraftHeld ReadCraftHeld(Keyboard k)
        {
            CraftHeld v=0;
            if (k.aKey.isPressed || k.leftArrowKey.isPressed) v|=CraftHeld.Left;
            if (k.dKey.isPressed || k.rightArrowKey.isPressed) v|=CraftHeld.Right;
            if (k.spaceKey.isPressed) v|=CraftHeld.Pour;
            return v;
        }

        private void StepWork(float dt,CraftButtons buttons,CraftHeld held)
        {
            if (work.workHelp) return;
            if (action == null) { action = CurrentBody.Find("Work"); actionStart = craftTime; }
            work.workAge += dt;
            if (work.workAge>=work.hintUntil) work.workHint=null;
            int left = (buttons & CraftButtons.Left)!=0 ? 1 : 0;
            int right = (buttons & CraftButtons.Right)!=0 ? 1 : 0;
            bool press = (buttons & CraftButtons.Press)!=0;
            switch (work.bench.trade)
            {
                case 0:
                    if ((held & CraftHeld.Pour)!=0)
                    {
                        work.pouring = true;
                        work.measure = Mathf.Clamp01(work.measure + dt * (.39f+.06f*Mathf.Sin(work.workAge*2)));
                    }
                    else if (work.pouring)
                    {
                        work.pouring = false;
                        if (Mathf.Abs(work.measure-work.oilMark) <= .09f)
                        {
                            if (++work.stage == 2) { FinishWork(); break; }
                            work.oilMark = work.oilMark < .55f ? .76f : .35f;
                            ShowWorkHint("Второй фитиль");
                        }
                        else ShowWorkHint(work.measure < work.oilMark ? "Не до метки" : "Перелив");
                        work.measure = 0;
                    }
                    break;
                case 1:
                    if ((buttons & CraftButtons.Undo)!=0 && work.cutCount>1) { work.cutCount--; work.workHint = null; break; }
                    int up = (buttons & CraftButtons.Up)!=0 ? 1 : 0;
                    int down = (buttons & CraftButtons.Down)!=0 ? 1 : 0;
                    if (left+right+up+down != 1) break;
                    int last = work.cut[work.cutCount-1];
                    int nx = last%3 + right-left, ny = last/3 + down-up;
                    if (nx is <0 or >2 || ny is <0 or >2) break;
                    int next = ny*3+nx;
                    if (next != work.pattern[work.cutCount]) { ShowWorkHint("Сверь надрез"); break; }
                    work.cut[work.cutCount++] = next;
                    work.workHint = null;
                    if (work.cutCount == work.cutLength) FinishWork();
                    break;
                case 2:
                    work.choice = (work.choice+right-left+3)%3;
                    if ((buttons & CraftButtons.Undo)!=0) work.herbIn[work.choice] = Mathf.Max(0,work.herbIn[work.choice]-1);
                    if (!press) break;
                    work.herbIn[work.choice] = Mathf.Min(4,work.herbIn[work.choice]+1);
                    ShowWorkHint(work.herbIn[work.choice] > work.herbWanted[work.choice] ? "Лишняя щепоть" : null);
                    if (work.herbIn[0]==work.herbWanted[0] && work.herbIn[1]==work.herbWanted[1] && work.herbIn[2]==work.herbWanted[2]) FinishWork();
                    break;
                case 3:
                    float lever = ((held & CraftHeld.Right)!=0 ? 1 : 0) -
                                  ((held & CraftHeld.Left)!=0 ? 1 : 0);
                    AdvanceSluice(lever,work.workAge);
                    if (work.grist >= 1) FinishWork();
                    break;
                case 4:
                    if (press) { StartPeal(); break; }
                    int lit = ListeningNote;
                    if (lit >= 0 && lit != work.sounded) { PlayChime(work.pattern[lit]); work.sounded = lit; }
                    if (work.workAge-work.replayFrom < work.cutLength*.58f+.2f) break;
                    int note = left!=0 ? 0 : (buttons & CraftButtons.Down)!=0 ? 1 : right!=0 ? 2 : -1;
                    if (note < 0) break;
                    PlayChime(note);
                    work.lastBell=note; work.struckAt=work.workAge;
                    if (work.pattern[work.stage] != note) { StartPeal(); ShowWorkHint("Слушай снова"); break; }
                    work.stage++;
                    work.workHint = null;
                    if (work.stage == work.cutLength) FinishWork();
                    break;
                case 5:
                    if ((buttons & CraftButtons.Turn)!=0) work.timberBow = !work.timberBow;
                    work.choice = (work.choice+right-left+4)%4;
                    if (!press) break;
                    if (work.choice != work.pattern[work.stage]) { ShowWorkHint("Шипы упираются"); break; }
                    if (++work.stage == 2) { FinishWork(); break; }
                    work.choice = (work.pattern[work.stage]+1+workRandom.Next(3))%4;
                    ShowWorkHint("Вторая вязка");
                    break;
            }
        }

        private void ShowWorkHint(string message) { work.workHint=message; work.hintUntil=work.workAge+1.65f; }

        // The handle sets the mean opening; irregular water pressure rocks the slats around it.
        // Sample the same water and award the same time in band regardless of the display frame rate.
        private float MillStream => MillStreamAt(work.millTick*MillStep);
        private bool MillInBand => Mathf.Abs(work.millGate-MillStream) <= MillBandHalf;
        private float MillStreamAt(float t) => .5f + .21f*Mathf.Sin(t*.86f+work.millSeed*.27f) + .09f*Mathf.Sin(t*1.57f+work.millSeed);
        private float MillSwayAt(float t) => .072f*Mathf.Sin(2.05f*t+work.millSeed) +
            .18f*(Mathf.PerlinNoise(work.millSeed,t*.82f)-.5f);

        private void AdvanceSluice(float lever, float elapsed)
        {
            int limit = Mathf.FloorToInt(elapsed / MillStep);
            while (work.millTick < limit && work.grist < 1)
            {
                float t = ++work.millTick * MillStep;
                float millSway = MillSwayAt(t);
                // Clip the handle travel too so pressure never winds up against either stop.
                work.millHandle = Mathf.Clamp(work.millHandle + lever*.73f*MillStep,-millSway,1-millSway);
                work.millGate = Mathf.Clamp01(work.millHandle + millSway);
                bool aligned = Mathf.Abs(work.millGate-MillStreamAt(t)) <= MillBandHalf;
                work.grist = Mathf.Clamp01(work.grist + MillStep*(aligned ? .23f : -.145f));
            }
        }
        private int ListeningNote
        {
            get
            {
                float note = (work.workAge-work.replayFrom)/.58f;
                int i = Mathf.FloorToInt(note);
                return i>=0 && i<work.cutLength && note-i<.76f ? i : -1;
            }
        }
        private void StartPeal() { work.replayFrom = work.workAge; work.stage = 0; work.sounded = -1; }

        private void BeginWork(Worksite site)
        {
            work.bench = site;
            work.workHelp = false;
            work.stage = work.choice = 0;
            work.workAge = work.measure = work.grist = 0;
            work.workHint = null;
            work.pouring = false;
            float fraction = (float)workRandom.NextDouble();
            work.oilMark = .33f + .4f*fraction;
            work.struckAt = -10;
            work.timberBow = site.orders%2==1;
            switch (site.trade)
            {
                case 1:
                    // A random self-avoiding cut. If it curls into a corner, a shorter stamp is still valid.
                    do
                    {
                        work.cut[0] = work.pattern[0] = workRandom.Next(9);
                        work.cutLength = work.cutCount = 1;
                        while (work.cutLength < 6)
                        {
                            int prev = work.pattern[work.cutLength-1], selected = -1, count = 0;
                            for (int i=0; i<9; i++)
                            {
                                if (Mathf.Abs(i%3-prev%3)+Mathf.Abs(i/3-prev/3)!=1 || Array.IndexOf(work.pattern,i,0,work.cutLength)>=0) continue;
                                if (workRandom.Next(++count)==0) selected=i;
                            }
                            if (selected<0) break;
                            work.pattern[work.cutLength++] = selected;
                        }
                    } while (work.cutLength<4);
                    break;
                case 2:
                    for (int i=0; i<3; i++) { work.herbWanted[i] = 1+workRandom.Next(3); work.herbIn[i]=0; }
                    break;
                case 3:
                    work.millTick = 0;
                    work.millSeed = (float)workRandom.NextDouble()*512;
                    work.millGate = .20f;
                    work.millHandle = work.millGate-MillSwayAt(0);
                    break;
                case 4:
                    work.cutLength = 3+site.orders%2;
                    for (int i=0; i<work.cutLength; i++)
                        work.pattern[i] = i==0 ? workRandom.Next(3) : (work.pattern[i-1]+1+workRandom.Next(2))%3;
                    StartPeal();
                    break;
                case 5:
                    // Four unique depths ensure exactly one fit for each tenon.
                    for (int i=0; i<4; i++) work.mortise[i]=i+1;
                    for (int i=3; i>0; i--) { int j = workRandom.Next(i+1); (work.mortise[i],work.mortise[j])=(work.mortise[j],work.mortise[i]); }
                    work.pattern[0] = workRandom.Next(4);
                    work.pattern[1] = (work.pattern[0]+1+workRandom.Next(3))%4;
                    work.choice = (work.pattern[0]+1+workRandom.Next(3))%4;
                    break;
            }
        }

        private void FinishWork()
        {
            var site = work.bench;
            work.bench = null;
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
                    work.workNotice = fire == null ? "Все огни горят. Масло готово." : "Дозорный факел зажжён. Масло готово.";
                    break;
                case 1:
                    int loaves = 2;
                    if (site.flour>0) { site.flour--; loaves++; }
                    else if (ItemCount(FordItem.Flour)>0) { TakeItem(FordItem.Flour,1); loaves++; }
                    AwardItem(FordItem.Bread,loaves-1);
                    SpawnItem(FordItem.Bread,1,site.door);
                    work.workNotice = loaves>2 ? "Мука мельника дала лишний каравай." : "Один каравай оставлен у пекарни.";
                    break;
                case 2:
                    AwardItem(FordItem.Bandage,1);
                    AwardItem(FordItem.WispSalt,1);
                    SpawnItem(FordItem.Bandage,1,site.door);
                    work.workNotice = "У дома оставлена перевязь. Соль готова.";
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
                    work.workNotice = oven!=null ? "Мука доставлена в пекарню." : "Амбары полны. Мука у мельницы.";
                    break;
                case 4:
                    bellUntil = craftTime+40;
                    foreach (var a in fauna) if ((a.at-site.door).sqrMagnitude < 180*180) a.depart=craftTime;
                    AwardItem(FordItem.WispSalt,1);
                    work.workNotice = "Дозор указывает на раненых и руны.";
                    break;
                case 5:
                    bool repaired = !bridgeMended;
                    if (repaired)
                    {
                        bridgeMended = true;
                        foreach (var cell in bridgeTrail) trail[cell.index]=cell.passage;
                        SetDrawing(bridgeArt,library["RepairBridge"].Find("Repaired").frames[0]);
                    }
                    if (!work.timberBow) AwardItem(FordItem.Snare,1);
                    else { AwardItem(FordItem.Crossbow,1); AwardItem(FordItem.Bolt,3); }
                    work.workNotice = (repaired ? "Мост открыт. " : "") + (work.timberBow ? "Готовы арбалет и три болта." : "Силки готовы к установке.");
                    break;
            }
            work.noticeUntil = craftTime+5.5f;
            AwardCoins(2);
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
            DrawPatrolRinger(CouncilElapsed);
            if (BellCutscene)
            {
                age = CouncilElapsed;
                rings = true;
                var work = PatrolCeremony ? null : councilCaller?.role.Find("Work");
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
            foreach (var clip in combatClips) if (clip) Destroy(clip);
        }
    }
}
