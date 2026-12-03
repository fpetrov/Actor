using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private sealed class PocketOwner
        {
            public readonly FordSatchel bag = new();
            public Resident focus, markedBy;
            public Vector2 home, destination, lastStep, trailStep, flightTarget;
            public float nextErrand, walkingClock, markEnd, markLength, snareEnd, snareLength, fedEnd, shotReady, lungeReady, hurtAt;
            public float flightStarted, flightUntil, flightReady, dazzledUntil;
            public bool trailStarted, flightArrived;
            public int repels, coins = StartingCoins;
            public bool wounded, patrolBleeding, lost, leftFoot, seeded;
            public FordItem markKind, restraint;
            public SpriteRenderer hand, flightInk;
            public float beforeFlightAlpha;
            public bool flightShrouded;
        }

        private sealed class LooseItem
        {
            public FordItem kind;
            public int count;
            public Vector2 at;
            public SpriteRenderer ink;
        }

        readonly Dictionary<Resident,PocketOwner> pocketOwners=new();
        readonly List<LooseItem> looseItems=new();
        readonly List<Resident> itemCandidates=new();
        readonly Dictionary<FordItem,Sprite> pocketIcons=new();
        SpriteRenderer targetSeal;
        bool satchelReady;
        PocketOwner Owner(Resident person)
        {
            if (!pocketOwners.TryGetValue(person,out var owner))
            {
                owner=new PocketOwner { home=person.at, destination=person.at, lastStep=person.at,
                    nextErrand=Time.timeSinceLevelLoad+2+person.offset*1.7f };
                pocketOwners.Add(person,owner);
            }
            return owner;
        }

        FordSatchel Bag => Owner(localResident).bag;
        int ActiveSlot => satchelReady ? Bag.Active : -1;
        FordItem ItemAt(int slot) => satchelReady ? Bag.Item(slot) : FordItem.None;
        int CountAt(int slot) => satchelReady ? Bag.Count(slot) : 0;
        void SelectItemSlot(int slot)
        {
            if (NetGuest) { NetSendCommand(NetSelect,w=>w.Write((byte)slot)); return; }
            if (!satchelReady || !CanHold(localResident)) return;
            Bag.Select(slot);
            RefreshFocus(false);
        }
        void MoveItemSlot(int from, int to)
        {
            if (NetGuest) { NetSendCommand(NetMoveSlot,w=>{ w.Write((byte)from); w.Write((byte)to); }); return; }
            if (satchelReady) { Bag.Move(from,to); RefreshFocus(false); }
        }
        void DropItemSlot(int from, bool wholeStack=true)
        {
            if (NetGuest) { NetSendCommand(NetDrop,w=>{ w.Write((byte)from); w.Write(wholeStack); }); return; }
            if (!satchelReady || !ResidentCanAct(localResident)) return;
            var kind=Bag.Item(from);
            int count=Bag.RemoveAt(from,wholeStack ? Bag.Count(from) : 1);
            if (count>0) { SpawnItem(kind,count,DropSpot(feet,worldHeading)); RefreshFocus(false); }
        }

        static string ItemName(FordItem item) => item switch {
            FordItem.Oil => "Лампадное масло", FordItem.Bread => "Ржаной хлеб", FordItem.Bandage => "Льняная повязка",
            FordItem.Flour => "Мельничная мука", FordItem.Crossbow => "Арбалет", FordItem.Bolt => "Тупой болт",
            FordItem.Snare => "Верёвочный силок", FordItem.WispSalt => "Соль блуждающих огней",
            FordItem.Resin => "Еловая смола", FordItem.Cloth => "Льняной лоскут", FordItem.Copper => "Медная проволока",
            FordItem.Glass => "Стекольный осколок", FordItem.SilverDust => "Серебряная пыль",
            FordItem.SunPowder => "Светосфера", FordItem.AshSeal => "Пепельная печать", FordItem.MirrorCharm => "Стекло личины",
            _ => "" };

        static string TradespersonName(Resident r) => r.role.name switch {
            "Lamplighter" => "Фонарщик", "Baker" => "Пекарь", "Miller" => "Мельник", "Herbalist" => "Травница",
            "Carpenter" => "Плотник", "BellKeeper" => "Звонарь", "Wolf" or "Werewolf" => "Оборотень", "Vampire" => "Вампир", _ => "Житель" };

        void PrepareSatchel()
        {
            foreach (FordItem item in System.Enum.GetValues(typeof(FordItem)))
            {
                if (item==FordItem.None) continue;
                var icon=Resources.Load<Sprite>("FordFlat/Hearth/"+item);
                if (!icon) throw new System.InvalidOperationException("Missing Ford pocket drawing: "+item);
                pocketIcons.Add(item,icon);
            }
            PrepareItemInks();
            // Travellers have moving ground contacts. Their static map placements must no longer reposition them.
            foreach (var person in residents)
            {
                Owner(person);
                standingScenery.RemoveAll(piece=>piece.ink==person.figure);
            }
            satchelReady=true;
            ResetSatchelRound();
        }

        void ResetSatchelRound()
        {
            if (!satchelReady) return;
            foreach (var item in looseItems) if (item.ink) Destroy(item.ink.gameObject);
            looseItems.Clear();
            ClearHearthEffects();
            foreach (var owner in pocketOwners.Values)
            {
                if (owner.hand) Destroy(owner.hand.gameObject);
                if (owner.flightInk) Destroy(owner.flightInk.gameObject);
            }
            pocketOwners.Clear();
            foreach (var person in residents)
            {
                var owner=Owner(person);
                person.figure.enabled=true;
                if (person!=localResident && !IsSecondTraveller(person)) continue;
                SeedTravellerBag(person);
            }
            // The watch deposits tools on separate patches beside the square; every tool is also renewable by work.
            Vector2 square=flatView.StartAt;
            SpawnItem(FordItem.WispSalt,2,DropSpot(square,new Vector2(-1,-.8f),26));
            SpawnItem(FordItem.Crossbow,1,DropSpot(square,new Vector2(.5f,-1),30));
            SpawnItem(FordItem.Bolt,4,DropSpot(square,new Vector2(1,-.15f),33));
            SpawnItem(FordItem.Snare,2,DropSpot(square,new Vector2(.9f,.8f),27));
            if (targetSeal) targetSeal.enabled=false;
        }

        void SeedTravellerBag(Resident person)
        {
            if (!satchelReady || person==null) return;
            var a=Owner(person);
            if (a.seeded) return;
            a.seeded=true;
            a.bag.Add(FordItem.Oil,1);
            a.bag.Add(FordItem.Bread,1);
            a.bag.Add(FordItem.Bandage,1);
        }

        int ItemCount(FordItem kind) => satchelReady ? Bag.Total(kind) : 0;
        bool TakeItem(FordItem kind,int count) => satchelReady && Bag.Take(kind,count);
        void AwardItem(FordItem kind,int count=1)
        {
            if (count<1 || kind==FordItem.None || !satchelReady) return;
            int overflow=count-Bag.Add(kind,count);
            if (overflow>0) SpawnItem(kind,overflow,DropSpot(feet,worldHeading));
        }

        Vector2 DropSpot(Vector2 origin,Vector2 direction,float distance=14)
        {
            if (direction.sqrMagnitude<.01f) direction=Vector2.up;
            direction.Normalize();
            for (int j=0;j<3;j++)
                for (int i=0;i<8;i++)
                {
                    int eighth=(i+1)/2*(i%2==1 ? 1 : -1);
                    var aim=(Vector2)(Quaternion.Euler(0,0,45*eighth)*(Vector3)direction);
                    var at=origin+aim*(distance*(1-j*.32f));
                    if (CanStand(at) && OpenSegment(origin,at)) return at;
                }
            return origin;
        }

        bool OpenSegment(Vector2 origin,Vector2 end)
        {
            int steps=Mathf.Max(1,Mathf.CeilToInt(Vector2.Distance(origin,end)/3));
            for (int j=1;j<=steps;j++)
                if (!CanStand(Vector2.Lerp(origin,end,(float)j/steps))) return false;
            return true;
        }

        void SpawnItem(FordItem kind,int count,Vector2 at)
        {
            if (count<1 || kind==FordItem.None || !satchelReady) return;
            if (!CanStand(at))
            {
                bool found=false;
                for (int radius=4;radius<=80 && !found;radius+=4)
                    for (int i=0;i<12;i++)
                    {
                        float rad=i*Mathf.PI/6;
                        var candidate=at+new Vector2(Mathf.Cos(rad),Mathf.Sin(rad))*radius;
                        if (!CanStand(candidate)) continue;
                        at=candidate; found=true; break;
                    }
                if (!found) at=feet;
            }
            foreach (var item in looseItems)
                if (item.kind==kind && (item.at-at).sqrMagnitude<8*8 && OpenSegment(at,item.at))
                { item.count+=count; return; }
            var ink=Place(ItemName(kind),pocketIcons[kind],at,0,false);
            ink.transform.localScale=Vector3.one*.77f;
            looseItems.Add(new LooseItem {kind=kind,count=count,at=at,ink=ink});
            PoseFigure(ink,at,4);
        }

        LooseItem NearestLooseItem()
        {
            LooseItem result=null;
            float best=25*25;
            foreach (var entry in looseItems)
            {
                float d=(entry.at-feet).sqrMagnitude;
                if (d>=best || !OpenSegment(feet,entry.at)) continue;
                result=entry; best=d;
            }
            return result;
        }

        bool CanPocketNearest(LooseItem item) => satchelReady && item!=null && CanHold(localResident) && Bag.CanAdd(item.kind);

        bool PickUpItem()
        {
            if (!CanHold(localResident)) return false;
            var entry=NearestLooseItem();
            if (entry==null) return false;
            int count=Bag.Add(entry.kind,entry.count);
            if (count==0) { ItemNotice("В сумке нет места"); return false; }
            ItemNotice("Подобрано · "+ItemName(entry.kind)+" ×"+count);
            if ((entry.count-=count)==0) { looseItems.Remove(entry); Destroy(entry.ink.gameObject); }
            return true;
        }

        static float UseRadius(FordItem kind) => kind switch {
            FordItem.Crossbow => 100, FordItem.WispSalt => 74, FordItem.Bandage => 29,
            FordItem.SunPowder => 56, FordItem.AshSeal => 22, FordItem.MirrorCharm => 39, _ => 0 };
        bool IsValidFocus(Resident person,float radius,FordItem kind)
        {
            if (person==null || person==localResident || ResidentFallen(person) || IsBatFlying(person) ||
                (feet-person.at).sqrMagnitude>radius*radius) return false;
            if (kind==FordItem.Bandage && !IsWoundedResident(person)) return false;
            return OpenSegment(feet,person.at);
        }
        void RefreshFocus(bool cycle)
        {
            var owner=Owner(localResident);
            var kind=owner.bag.Equipped;
            float radius=UseRadius(kind);
            if (radius==0) { owner.focus=null; return; }
            if (!cycle && IsValidFocus(owner.focus,radius,kind)) return;
            itemCandidates.Clear();
            foreach (var person in residents)
                if (IsValidFocus(person,radius,kind)) itemCandidates.Add(person);
            itemCandidates.Sort((a,b)=>(a.at-feet).sqrMagnitude.CompareTo((b.at-feet).sqrMagnitude));
            int current=itemCandidates.IndexOf(owner.focus);
            owner.focus=itemCandidates.Count>0 ? itemCandidates[cycle ? (current+1)%itemCandidates.Count : 0] : null;
        }

        bool CanHold(Resident person) => ResidentCanAct(person) && !ResidentIsWolf(person) &&
            (person!=localResident || !ChangingShape) && person.waitAtFire<2.8f;
        bool ResidentFallen(Resident p) => p!=null && pocketOwners.TryGetValue(p,out var a) && a.lost;
        bool IsWoundedResident(Resident p) => p!=null && pocketOwners.TryGetValue(p,out var a) && a.wounded;
        bool IsSnaredResident(Resident p) => p!=null && pocketOwners.TryGetValue(p,out var a) && a.snareEnd>Time.timeSinceLevelLoad;
        bool IsIncapacitated(Resident p) => IsWoundedResident(p) && !Owner(p).patrolBleeding;
        bool ResidentCanAct(Resident p) => p!=null && !ResidentFallen(p) && !IsIncapacitated(p) &&
            !IsSnaredResident(p) && !IsBatFlying(p) && (!pocketOwners.TryGetValue(p,out var a) ||
                a.dazzledUntil-Time.timeSinceLevelLoad<=SunSlowSeconds-SunStunSeconds);
        float ResidentMovementScale(Resident p)
        {
            if (!ResidentCanAct(p)) return 0;
            if (!pocketOwners.TryGetValue(p,out var a)) return 1;
            float now=Time.timeSinceLevelLoad;
            return (a.fedEnd>now ? 1.18f : 1) * (a.dazzledUntil>now ? .58f : 1) * (a.patrolBleeding ? .64f : 1);
        }
        float SatchelMovementScale => localResident!=null && satchelReady ? ResidentMovementScale(localResident) : 1;
        int WolfRepels(Resident person) => person!=null && pocketOwners.TryGetValue(person,out var a) ? a.repels : 0;

        bool WoundResident(Resident victim)
        {
            if (victim==null || !satchelReady || IsWoundedResident(victim) || ResidentFallen(victim) || IsBatFlying(victim)) return false;
            var owner=Owner(victim);
            owner.wounded=true; owner.hurtAt=Time.timeSinceLevelLoad; owner.bag.Stow(); return true;
        }
        bool WolfCanLunge => satchelReady && wolfForm && !ChangingShape && ResidentCanAct(localResident) &&
            pocketOwners.TryGetValue(localResident,out var hunter) && hunter.lungeReady<=Time.timeSinceLevelLoad;
        Resident WolfPreyNear()
        {
            if (!WolfCanLunge) return null;
            Resident victim=null;
            float best=28*28;
            foreach (var p in residents)
            {
                if (p==localResident || IsWoundedResident(p) || ResidentFallen(p) || ResidentIsWolf(p)) continue;
                float d=(p.at-feet).sqrMagnitude;
                if (d>best || !OpenSegment(feet,p.at)) continue;
                victim=p; best=d;
            }
            return victim;
        }
        bool WolfStrikeResident()
        {
            if (!WolfCanLunge) return false;
            var victim=WolfPreyNear();
            Owner(localResident).lungeReady=Time.timeSinceLevelLoad+1.2f;
            if (!WoundResident(victim)) return false;
            RememberCouncilWitness(localResident, CouncilSight.Attack);
            ItemNotice(TradespersonName(victim)+" ранен · помощь до рассвета");
            return true;
        }
        Resident HurtVillagerNear()
        {
            if (!satchelReady || !ResidentCanAct(localResident) || Bag.Total(FordItem.Bandage)==0) return null;
            if (Owner(localResident).patrolBleeding) return localResident;
            Resident victim=null;
            float best=29*29;
            foreach (var other in residents)
            {
                if (!IsValidFocus(other,29,FordItem.Bandage)) continue;
                float d=(feet-other.at).sqrMagnitude;
                if (d<best) { best=d; victim=other; }
            }
            return victim;
        }
        bool TryRescueNearby()
        {
            var victim=HurtVillagerNear();
            if (victim==null || !Bag.Take(FordItem.Bandage,1)) return false;
            ClearWound(victim);
            ItemNotice(victim == localResident ? "Кровотечение остановлено" : "Перевязка завершена · "+TradespersonName(victim));
            return true;
        }
        bool WoundedVillagerNear(Vector2 origin,out Vector2 location)
        {
            float best=float.PositiveInfinity;
            location=origin;
            foreach (var p in residents)
            {
                if (!IsWoundedResident(p)) continue;
                float d=(p.at-origin).sqrMagnitude;
                if (d>=best) continue;
                location=p.at; best=d;
            }
            return best<float.PositiveInfinity;
        }
        void SatchelDawn()
        {
            if (!satchelReady) return;
            foreach (var a in pocketOwners.Values)
            {
                if (!a.wounded) continue;
                a.wounded=a.patrolBleeding=false; a.lost=true;
            }
        }

        void ItemNotice(string message) => TellRunes(message,Time.timeSinceLevelLoad);
        string SatchelPrompt
        {
            get
            {
                if (!satchelReady) return null;
                if (Owner(localResident).patrolBleeding) return Bag.Total(FordItem.Bandage)>0
                    ? MobileTouchActive ? "Кровотечение · перевязка" : "R  Перевязать себя"
                    : "Кровотечение · нужна повязка до рассвета";
                if (IsWoundedResident(localResident)) return "Ранение · нужна повязка до рассвета";
                if (CouncilSpectating) return "Наблюдение · F2 — следующий житель";
                if (ResidentFallen(localResident)) return "Погиб на рассвете";
                if (IsSnaredResident(localResident)) return "Путы держат ноги";
                var nearest=NearestLooseItem();
                var owner=Owner(localResident);
                var kind=Bag.Equipped;
                if (nearest!=null && !ResidentIsWolf(localResident)) return "Z  Поднять · "+ItemName(nearest.kind)+" ×"+nearest.count;
                if (kind==FordItem.None) return null;
                if (UseRadius(kind)>0)
                    return owner.focus!=null ? "X  "+ItemVerb(kind)+" · "+TradespersonName(owner.focus)+"    V  Сменить цель"
                        : kind==FordItem.Bandage ? "Подойдите к раненому" : "Подойдите ближе к жителю";
                return "X  "+ItemVerb(kind);
            }
        }
        static string ItemVerb(FordItem item) => item switch {
            FordItem.Crossbow=>"Выстрелить",FordItem.WispSalt=>"Положить метку",FordItem.Bandage=>"Перевязать",
            FordItem.Oil=>"Заправить факел",FordItem.Bread=>"Съесть хлеб",FordItem.Snare=>"Поставить силок",
            FordItem.Flour=>"Рассыпать муку",FordItem.Bolt=>"Нужен арбалет",
            FordItem.SunPowder=>"Ослепить",FordItem.AshSeal=>"Наложить печать",FordItem.MirrorCharm=>"Проверить зеркало",_=>"" };

        bool CanUseHeldItemNow => satchelReady && CanHold(localResident) && Bag.Equipped!=FordItem.None &&
            HeldItemProblem(out _,out _)==null;

        bool CanCycleItemTarget
        {
            get
            {
                if (!satchelReady || !CanHold(localResident)) return false;
                var owner=Owner(localResident);
                var kind=owner.bag.Equipped; float radius=UseRadius(kind);
                if (radius==0 || owner.focus==null) return false;
                foreach (var p in residents)
                    if (p!=owner.focus && IsValidFocus(p,radius,kind)) return true;
                return false;
            }
        }

        string HeldItemProblem(out Fixture torch,out Vector2 snareAt)
        {
            torch=null; snareAt=default;
            var a=Owner(localResident);
            var kind=a.bag.Equipped;
            float radius=UseRadius(kind), now=Time.timeSinceLevelLoad;
            if (radius>0 && !IsValidFocus(a.focus,radius,kind) && !(kind==FordItem.Bandage && a.patrolBleeding))
                return kind==FordItem.Bandage ? "Рядом нет раненого" : "Нужна цель в пределах видимости";
            switch (kind)
            {
                case FordItem.Oil:
                    float best=34*34;
                    foreach (var fire in torches)
                    {
                        float d=((Vector2)fire.position-feet).sqrMagnitude;
                        if (fire.lit || d>best) continue;
                        best=d; torch=fire;
                    }
                    return torch==null ? "Подойдите к погасшему факелу" : null;
                case FordItem.Bread:
                    return a.fedEnd>now ? "Хлеб ещё греет" : null;
                case FordItem.Crossbow:
                    if (a.shotReady>now) return "Арбалет взводится";
                    if (Bag.Total(FordItem.Bolt)==0) return "Нужен хотя бы один болт";
                    return IsSnaredResident(a.focus) || IsWoundedResident(a.focus) ? "Цель уже обездвижена" : null;
                case FordItem.Snare:
                    snareAt=DropSpot(feet,worldHeading,17);
                    foreach (var s in watchSnares)
                        if ((s.at-snareAt).sqrMagnitude<14*14) return "Рядом уже есть силок";
                    return null;
                case FordItem.Bolt: return "Выберите арбалет для выстрела";
                case FordItem.Resin: case FordItem.Cloth: case FordItem.Copper:
                case FordItem.Glass: case FordItem.SilverDust: return "Сырьё для мастерской";
                case FordItem.SunPowder: return Owner(a.focus).dazzledUntil>now ? "Цель уже ослеплена" : null;
                default: return null;
            }
        }

        void UseActiveItem()
        {
            if (!CanHold(localResident)) return;
            RefreshFocus(false);
            var a=Owner(localResident);
            var kind=a.bag.Equipped;
            float now=Time.timeSinceLevelLoad;
            string problem=HeldItemProblem(out var torch,out var snareAt);
            if (problem!=null) { ItemNotice(problem); return; }
            switch (kind)
            {
                case FordItem.Oil:
                    SetTorchLit(torch,true);
                    ItemNotice("Масло вспыхнуло в чаше"); break;
                case FordItem.Bread:
                    a.fedEnd=now+BreadSeconds;
                    ItemNotice("Сытный шаг · на время вы быстрее"); break;
                case FordItem.WispSalt:
                    PlaceMark(a.focus,localResident,kind,now,SaltSeconds);
                    ItemNotice("Соль взяла след · "+TradespersonName(a.focus)); break;
                case FordItem.SunPowder:
                    Owner(a.focus).dazzledUntil=now+SunSlowSeconds;
                    ItemNotice("Солнечный прах ослепил цель"); break;
                case FordItem.AshSeal:
                    var victim=Owner(a.focus);
                    victim.lost=true; victim.wounded=victim.patrolBleeding=false; victim.hurtAt=now; victim.bag.Stow();
                    ItemNotice("Пепельная печать погасила жизнь"); CheckWatchVictory(); break;
                case FordItem.MirrorCharm:
                    ItemNotice(IsMarkedMonster(a.focus)
                        ? vampireNight ? "Зеркало · след вампира" : "Зеркало · след оборотня"
                        : "Зеркало · человеческое отражение");
                    break;
                case FordItem.Bandage:
                    var patient = IsValidFocus(a.focus, UseRadius(FordItem.Bandage), kind) ? a.focus : localResident;
                    ClearWound(patient);
                    if (localResident.role.Find("Rescue") is Motion rescue) { action=rescue; actionStart=now; }
                    ItemNotice("Кровь остановлена · "+TradespersonName(patient)); break;
                case FordItem.Crossbow:
                    Bag.Take(FordItem.Bolt,1);
                    a.shotReady=now+1.5f;
                    Vector2 aim=a.focus.at-feet;
                    if (aim.sqrMagnitude>0) { worldHeading=aim.normalized; heading=FacingFire(ToScreen(aim)); }
                    ShootBolt(localResident,a.focus,now);
                    ItemNotice("Болт выпущен · "+TradespersonName(a.focus)); return;
                case FordItem.Snare:
                    LayWatchSnare(snareAt,localResident,now);
                    ItemNotice("Силок поставлен"); break;
                case FordItem.Flour:
                    SprinkleFlour(DropSpot(feet,worldHeading,13),localResident,now);
                    ItemNotice("Мука покажет следы на дороге"); break;
                default: return;
            }
            Bag.Take(kind,1);
            RefreshFocus(false);
        }

        void UpdateSatchel(float time,float dt,bool allowInput)
        {
            if (!satchelReady) return;
            foreach (var p in residents)
            {
                if (p!=localResident && !IsSecondTraveller(p) && !IsWatchHunter(p)) WalkVillageErrand(p,time,dt);
                var a=Owner(p);
                if (!CanHold(p)) a.bag.Stow();
                if (IsIncapacitated(p) || a.lost)
                {
                    var clip=p.role.Find("Wounded") ?? p.role.Find("IdleSouth");
                    if (clip!=null) SetDrawing(p.figure,clip.At(a.lost ? clip.length-.001f : time-a.hurtAt));
                    p.breath.enabled=false;
                    if (a.lost) p.figure.color=new Color(.60f,.58f,.64f);
                }
            }
            RefreshFocus(false);
            var keys=Keyboard.current;
            if (allowInput && keys!=null)
            {
                if (!VampireForm && keys.vKey.wasPressedThisFrame) RefreshFocus(true);
                if (keys.zKey.wasPressedThisFrame) PickUpItem();
                if (keys.xKey.wasPressedThisFrame) UseActiveItem();
                if (keys.bKey.wasPressedThisFrame) DropItemSlot(ActiveSlot,false);
                PollSecondPockets(keys);
            }
            foreach (var p in residents) DrawItemInHand(p);
            foreach (var item in looseItems)
                PoseFigure(item.ink,item.at,4+.5f*Mathf.Sin(time*2+item.at.x*.1f));
            UpdateItemEffects(time);
            DrawFocus(time);
        }

        void PollSecondPockets(Keyboard keys)
        {
            int slot=keys.numpad1Key.wasPressedThisFrame ? 0 : keys.numpad2Key.wasPressedThisFrame ? 1 :
                keys.numpad3Key.wasPressedThisFrame ? 2 : keys.numpad4Key.wasPressedThisFrame ? 3 : keys.numpad5Key.wasPressedThisFrame ? 4 : -1;
            bool select=keys.hKey.wasPressedThisFrame, pick=keys.uKey.wasPressedThisFrame, use=keys.oKey.wasPressedThisFrame,
                focus=keys.yKey.wasPressedThisFrame, drop=keys.commaKey.wasPressedThisFrame;
            if (!(slot>=0 || select || pick || use || focus || drop)) return;
            WithSecondTraveller(() => {
                if (slot>=0) SelectItemSlot(slot);
                if (select && CanHold(localResident)) Bag.SelectNext();
                if (pick) PickUpItem();
                if (focus) RefreshFocus(true);
                if (use) UseActiveItem();
                if (drop) DropItemSlot(ActiveSlot,false);
            });
        }

        void WalkVillageErrand(Resident p,float time,float dt)
        {
            var a=Owner(p);
            if (!ResidentCanAct(p)) { PoseFigure(p.figure,p.at); return; }
            var delta=a.destination-p.at;
            if (delta.sqrMagnitude<1)
            {
                if (time<a.nextErrand) { PoseFigure(p.figure,p.at); return; }
                a.nextErrand=time+Between(5,12);
                var dir=(Vector2)(Quaternion.Euler(0,0,Between(0,360))*Vector3.right);
                Vector2 to=DropSpot(a.home,dir,Between(15,36));
                a.destination=OpenSegment(p.at,to) ? to : p.at;
                return;
            }
            float step=Mathf.Min(delta.magnitude,Mathf.Min(.10f,dt)*15);
            var next=p.at+delta.normalized*step;
            if (!CanStand(next)) { a.destination=p.at; return; }
            p.at=next;
            p.facing=FacingFire(ToScreen(delta));
            a.walkingClock+=step/43;
            var walk=p.role.Find("Walk"+p.facing);
            if (walk!=null) SetDrawing(p.figure,walk.At(a.walkingClock));
            PoseFigure(p.figure,p.at);
        }

        void DrawItemInHand(Resident p)
        {
            var a=Owner(p);
            var item=a.bag.Equipped;
            if (item==FordItem.None || !p.figure.enabled)
            {
                if (a.hand) a.hand.enabled=false;
                return;
            }
            if (!a.hand) a.hand=Place("В руке",pocketIcons[item],p.at,0,false);
            SetDrawing(a.hand,pocketIcons[item]);
            string facing=p==localResident ? heading : p.facing;
            int sign=facing=="West" || facing=="North" ? -1 : 1;
            float bob=p==localResident && (feet-previousFeet).sqrMagnitude>.01f ? Mathf.Sin(gaitTime*18)*.65f : 0;
            float recoil=item==FordItem.Crossbow ? Mathf.Clamp01((a.shotReady-Time.timeSinceLevelLoad-1.3f)/.20f) : 0;
            var offset=FromScreen(new Vector2(sign*(7-recoil*2),-11-bob-recoil));
            a.hand.enabled=true;
            a.hand.flipX=sign<0;
            a.hand.color=p.figure.color;
            a.hand.transform.localScale=Vector3.one*(item==FordItem.Crossbow ? .85f : .64f);
            int order=ViewDepth(p.at,facing=="North" ? -1 : 2);
            a.hand.transform.SetLocalPositionAndRotation(World(p.at+offset)+DepthOffset(order),upright*Quaternion.Euler(0,0,sign*recoil*12));
            a.hand.sortingOrder=order;
        }
    }
}
