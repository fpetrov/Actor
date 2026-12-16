using System.Collections.Generic;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum Vigil { Free, OnWatch, VillageWins, WolfWins }
        private Vigil vigil;
        private string watchResult;
        private const int WatchWorkGoal = 3;
        private int watchJobs, watchDay, hunterRunes, hunterWaypoint;
        private bool hunterIsWolf, hunterMoving;
        private Resident watchHunter, rivalTraveller;
        private Drawing hunterCivilian;
        private Vector2 hunterDestination, hunterDirection;
        private float hunterRepath, hunterStrike, hunterTransform, hunterGait;
        private float hunterLastLunge=-1000;
        private readonly List<Vector2> hunterPath = new();
        private static bool replayWatch, replayPair, replayDuel;
        private static int replayJob, replayOtherJob;

        private bool WatchRunning => vigil == Vigil.OnWatch;
        private bool WatchFinished => vigil == Vigil.VillageWins || vigil == Vigil.WolfWins;
        private bool IsWatchHunter(Resident person) => person != null && person == watchHunter;
        private string WatchCaption => vigil switch
        {
            Vigil.OnWatch => "Ночной дозор · день " + watchDay,
            Vigil.VillageWins => "Деревня устояла",
            // A guest may never have seen the transformation. A missing vampire
            // flag is not evidence of a werewolf.
            Vigil.WolfWins when NetGuest && !carriesWolfMark => "Деревня пала",
            Vigil.WolfWins => vampireNight ? "Ночь вампира" : "Волчья ночь",
            _ => ""
        };
        private string NextWatchHint => NetGuest && net.LocalPeer!=net.OwnerPeer ? "Ждём хозяина комнаты" :
            NetGuest && net.Peers.Length<2 ? "Ждём второго путника" : MobileTouchActive ? "Новый дозор" : "F3   Новый дозор";
        private string WatchObjective
        {
            get
            {
                if (WatchFinished) return watchResult+" · "+NextWatchHint;
                if (!WatchRunning) return "";
                if (WatchSpectating)
                {
                    if (MobileTouchActive) return "Наблюдение · Смените путника, чтобы осмотреть деревню.";
                    return NetGuest ? "Наблюдение · F2 — другой житель" : "Наблюдение · F2 — другой житель · F3 — новый дозор";
                }
                if (rivalTraveller == localResident) return "Сними 3 руны. Монстр победит, если в деревне не останется мирных.";
                return FieldOrderRequired
                    ? "Заказы " + WatchOrdersShown + "/" + WatchWorkGoal + " · Нужно одно полевое поручение. Спаси раненых."
                    : "Заказы " + watchJobs + "/" + WatchWorkGoal + " · Спаси раненых. Монстра можно изгнать или дважды остановить.";
            }
        }

        private void ResumeWatch()
        {
            if (!replayWatch) return;
            replayWatch = false;
            profession = replayJob;
            if (replayPair)
            {
                AddSecondTraveller();
                otherPose.job = replayOtherJob;
            }
            BeginWatch(replayDuel);
        }

        private void ReplayWatch(bool duel)
        {
            replayPair = secondTraveller != null;
            replayDuel = duel;
            replayJob = profession; replayOtherJob = otherPose.job;
            replayWatch = true;
            ReloadVillageScene();
        }

        private void ReloadVillageScene()
        {
#if UNITY_EDITOR
            if (Application.isEditor)
            {
                UnityEditor.SceneManagement.EditorSceneManager.LoadSceneInPlayMode(gameObject.scene.path,
                    new LoadSceneParameters(LoadSceneMode.Single));
                return;
            }
#endif
            SceneManager.LoadScene(gameObject.scene.buildIndex);
        }

        private void BeginWatch(bool duel)
        {
            vigil = Vigil.OnWatch;
            watchJobs = 0;
            watchDay = 1;
            vampireNight=weather.Next(2)==0;
            batDestination=-1;
            ResetVillageJobs();
            ResetCouncil();
            // A new watch starts in daylight, even if called after exploring the valley at night.
            timeOfDay = WatchStart;
            ResetMarketRound();
            wolfForm = carriesWolfMark = otherPose.marked = otherPose.wolf = false;
            runeCount = otherPose.runes = 0;
            morph = otherPose.morph = 0;
            action = null;
            if (duel && secondTraveller != null)
            {
                rivalTraveller = weather.Next(2) == 0 ? localResident : secondTraveller;
                carriesWolfMark = rivalTraveller == localResident;
                otherPose.marked = rivalTraveller == secondTraveller;
            }
            else
            {
                var eligible = residents.FindAll(r => r != localResident && r != secondTraveller && !ResidentFallen(r) && r.usual != null);
                if (eligible.Count == 0) { vigil = Vigil.Free; return; }
                watchHunter = eligible[weather.Next(eligible.Count)];
                hunterCivilian = watchHunter.role;
                hunterDirection = Vector2.up;
                hunterRepath = hunterStrike = 0;
                hunterRunes = 0;
                hunterIsWolf = false;
                hunterLastLunge=hunterTransform=-1000;
            }
            TellRunes("Дозор начался · три общих дела и рассвет без новых смертей от ран", Time.timeSinceLevelLoad);
        }

        private bool FieldOrderRequired => (NetAuthority || NetGuest) && !villageFieldOrderDone;
        private int WatchOrdersShown => FieldOrderRequired ? Mathf.Min(watchJobs, WatchWorkGoal - 1) : watchJobs;
        private bool WatchOrderReady(bool networked) => watchJobs >= WatchWorkGoal && (!networked || villageFieldOrderDone);

        private void RecordWatchFieldOrder()
        {
            if (WatchRunning && localResident != rivalTraveller) villageFieldOrderDone = true;
            RecordWatchCraft();
        }

        private void RecordWatchCraft()
        {
            if (WatchRunning && localResident != rivalTraveller) watchJobs = Mathf.Min(WatchWorkGoal, watchJobs + 1);
        }

        private void EndWatch(Vigil outcome, string result)
        {
            EndPatrols();
            vigil = outcome;
            watchResult = result;
            hunterMoving = false;
            action = null;
            TellRunes(result, Time.timeSinceLevelLoad);
        }

        private void CheckWatchVictory()
        {
            var enemy = rivalTraveller ?? watchHunter;
            if (WatchRunning && enemy != null && ResidentFallen(enemy))
                EndWatch(Vigil.VillageWins, "Дозор остановил монстра");
            else if (WatchRunning && enemy != null && WolfRepels(enemy) >= 2)
                EndWatch(Vigil.VillageWins, "Дозор дважды остановил монстра");
        }

        private void CheckWatchAfterLoss()
        {
            CheckWatchVictory();
            var monster = rivalTraveller ?? watchHunter;
            if (WatchRunning && monster != null && !residents.Exists(person => person != monster && !ResidentFallen(person)))
                EndWatch(Vigil.WolfWins, "В деревне не осталось мирных жителей");
        }

        private void SwitchFromFallenTraveller()
        {
            if (!WatchSpectating || secondTraveller == null || ResidentFallen(secondTraveller)) return;
            ChangeTraveller();
            previousFeet = feet;
        }

        private void ResolveWatchDawn()
        {
            EndPatrols();
            var monster = rivalTraveller ?? watchHunter;
            bool villagersDied = WatchRunning && residents.Exists(person => person != monster &&
                !ResidentFallen(person) && IsWoundedResident(person));
            SatchelDawn();
            VillageJobsAtDawn();
            CouncilDawn();
            CheckWatchAfterLoss();
            if (!WatchRunning) return;
            SwitchFromFallenTraveller();
            if (!villagersDied && WatchOrderReady(NetAuthority))
                EndWatch(Vigil.VillageWins, "Заказы готовы, утром нет новых погибших от ран");
            else
            {
                watchDay++;
                if (watchHunter != null)
                {
                    watchHunter.role = hunterCivilian;
                    watchHunter.winter = library[hunterCivilian.name + "Winter"];
                    hunterTransform=hunterIsWolf ? Time.timeSinceLevelLoad : -1000;
                    hunterIsWolf = false;
                    hunterRunes = 0;
                    hunterRepath = 0;
                    hunterPath.Clear();
                }
                TellRunes(villagersDied ? "Рассвет · есть погибшие от ран, дозор продолжается" :
                    "Рассвет · дозор продолжается до готовности трех общих дел", Time.timeSinceLevelLoad);
            }
        }

        private void StepWatchHunter(float time, float dt)
        {
            var hunter = watchHunter;
            hunterMoving = false;
            if (!ResidentCanAct(hunter)) return;
            if (!hunterIsWolf && hunterRunes >= 3 && MoonIsUp)
            {
                RememberCouncilWitness(hunter, CouncilSight.Change);
                hunterIsWolf = true;
                hunterTransform = time;
                hunterRepath = 0;
                hunterPath.Clear();
            }
            string facing = FacingFire(ToScreen(hunterDirection));
            var transformClip=hunterCivilian.Find("Transform");
            if ((hunterIsWolf || NetAuthority) && time-hunterTransform < transformClip.length)
            {
                float age=Mathf.Max(0,time-hunterTransform);
                hunter.facing=facing;
                float shape=Mathf.Clamp01(age/transformClip.length);
                DrawMonsterMorph(hunter,hunterCivilian,hunterIsWolf ? shape : 1-shape,time);
                return;
            }

            bool traveling = false;
            Vector2 destination = hunter.at;
            if (hunterIsWolf)
            {
                // A lit hearth gives a rescuer room to bandage a victim.
                Resident quarry = null;
                float best = float.PositiveInfinity;
                foreach (var person in residents)
                {
                    if (person == hunter || ResidentFallen(person) || IsWoundedResident(person) || HeatAt(person.at) != null) continue;
                    float distance = (person.at-hunter.at).sqrMagnitude;
                    if (distance >= best) continue;
                    best = distance; quarry = person;
                }
                if (quarry != null)
                {
                    if (HuntFromRoost(hunter,quarry,time)) return;
                    destination = quarry.at;
                    traveling = best > 18*18;
                    if (best <= 22*22 && time >= hunterStrike && OpenSegment(hunter.at, destination) && WoundResident(quarry))
                    {
                        RememberCouncilWitness(hunter, CouncilSight.Attack);
                        hunterDirection = (destination-hunter.at).normalized;
                        hunterStrike = time + 12;
                        hunterLastLunge = time;
                        TellRunes("В темноте раздался крик · рану нужно перевязать до рассвета", time);
                    }
                }
            }
            else if (hunterRunes < 3)
            {
                int nearest = -1;
                float best = float.PositiveInfinity;
                for (int i=0; i<stones.Count; i++)
                {
                    if (stones[i].phase != StonePhase.Charged) continue;
                    float d = (wildMap.sites[i].Point-hunter.at).sqrMagnitude;
                    if (d >= best) continue;
                    best=d; nearest=i;
                }
                if (nearest >= 0)
                {
                    destination = wildMap.sites[nearest].Point;
                    traveling = best > 29*29;
                    if (!traveling)
                    {
                        stones[nearest].phase = StonePhase.Spent;
                        stones[nearest].since = time;
                        hunterRunes++;
                        RememberCouncilWitness(hunter, CouncilSight.Rune);
                        hunterRepath = 0;
                    }
                }
            }
            if (traveling) MoveHunter(destination, time, dt);
            var body = hunterIsWolf ? library[MonsterDrawingName] : hunterCivilian;
            hunter.role = body;
            hunter.winter = library[body.name + "Winter"];
            facing = hunter.facing = FacingFire(ToScreen(hunterDirection));
            bool lunging = hunterIsWolf && time-hunterLastLunge < .55f;
            var gait = lunging ? "Lunge" : hunterMoving ? (hunterIsWolf ? "Run" : "Walk") : "Idle";
            SetDrawing(hunter.figure, body.Find(gait + facing).At(lunging ? time-hunterLastLunge : hunterMoving ? hunterGait : time));
            PoseFigure(hunter.figure, hunter.at);
        }

        private void MoveHunter(Vector2 target, float time, float dt)
        {
            Vector2 at = watchHunter.at, next;
            if ((target-at).sqrMagnitude < 90*90 && OpenSegment(at,target)) next = target;
            else
            {
                if (time >= hunterRepath && (hunterWaypoint >= hunterPath.Count || (target-hunterDestination).sqrMagnitude > 18*18))
                {
                    PlanHunterRoute(at,target);
                    hunterRepath = time + .55f;
                }
                if (hunterWaypoint >= hunterPath.Count) return;
                next = hunterPath[hunterWaypoint];
            }
            float speed = (hunterIsWolf ? 90f : 68f) * ResidentMovementScale(watchHunter);
            Vector2 moved = WalkOnPaths(at, Vector2.ClampMagnitude(next-at,speed*Mathf.Min(.1f,dt)));
            if ((next-moved).sqrMagnitude < 1) hunterWaypoint++;
            else if ((moved-at).sqrMagnitude < .001f) hunterWaypoint = hunterPath.Count;
            if (moved == at) return;
            hunterDirection = (moved-at).normalized;
            hunterGait += Vector2.Distance(at,moved)/(hunterIsWolf ? 94 : 78);
            watchHunter.at = moved;
            hunterMoving = true;
        }

        private void PlanHunterRoute(Vector2 from, Vector2 to)
        {
            hunterDestination = to; hunterWaypoint = 0;
            PlanVillageRoute(from, to, hunterPath);
        }

        private void PlanVillageRoute(Vector2 from, Vector2 to, List<Vector2> path)
        {
            path.Clear();
            // Join the shared trail network from doorways and from between grid points.
            int start = Node(from), sx = start%trailWidth, sy = start/trailWidth;
            float nearest = float.PositiveInfinity;
            int anchor = -1;
            for (int dy=-3;dy<=3;dy++)
                for (int dx=-3;dx<=3;dx++)
                {
                    if (!OpenNode(sx+dx,sy+dy)) continue;
                    int node = sx+dx + (sy+dy)*trailWidth;
                    Vector2 point = TrailPoint(node);
                    float d = (from-point).sqrMagnitude;
                    if (d >= nearest || !OpenSegment(from,point)) continue;
                    anchor = node; nearest = d;
                }
            if (anchor < 0) return;
            int goal = Node(to), head = 0, tail = 1, best = anchor;
            float bestDistance = (TrailPoint(anchor)-to).sqrMagnitude;
            queue[0]=anchor; parentNode[anchor]=-1; visited[anchor]=++searchId;
            while (head < tail)
            {
                int cur=queue[head++], x=cur%trailWidth, y=cur/trailWidth;
                if (cur==goal || (TrailPoint(cur)-to).sqrMagnitude<9*9) { best=cur; break; }
                foreach (var step in TrailSteps)
                {
                    int nx=x+step.x, ny=y+step.y;
                    if (!OpenNode(nx,ny) || (step.x!=0 && step.y!=0 && (!OpenNode(nx,y)||!OpenNode(x,ny)))) continue;
                    int n=nx+ny*trailWidth;
                    if (visited[n]==searchId) continue;
                    visited[n]=searchId;
                    Vector2 p=TrailPoint(n);
                    if (AltarBlocks(p) || CraftBridgeGap(p) || CouncilWorldBlocks(p) || MarketBlocks(p)) continue;
                    queue[tail++]=n; parentNode[n]=cur;
                    float d=(p-to).sqrMagnitude;
                    if (d<bestDistance) { bestDistance=d; best=n; }
                }
            }
            for (int n=best;n>=0;n=parentNode[n]) path.Add(TrailPoint(n));
            path.Reverse();
        }
    }
}
