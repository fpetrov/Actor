using System.IO;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const byte NetBatFlight = 0x33;
        private const float BatFlightSeconds = 1.80f, BatCooldown = 42, RoostReach = 33;
        private const float BatHandoff = .93f;
        private const float SunFlashSeconds = 1.75f, SunStunSeconds = .85f, SunSlowSeconds = 4.2f;
        private bool vampireNight;
        private int batDestination = -1;

        private static readonly string[] RoostNames = { "Старая часовня", "Мельница", "Лесная опушка", "Переправа", "Северный мост" };
        private static readonly Vector2[] RoostPositions = {
            new(851,253), new(1168,739), new(397,442), new(1331,1073), new(1245,331)
        };
        private readonly Vector2[] roosts = new Vector2[RoostPositions.Length];
        private readonly bool[] roostOpen = new bool[RoostPositions.Length];

        private string MonsterDrawingName => !flatView ? "Wolf" : vampireNight ? "Vampire" : "Werewolf";
        private static bool IsMonsterDrawing(Drawing drawing) => drawing != null && drawing.name is "Wolf" or "Werewolf" or "Vampire";
        private string MonsterTitle => vampireNight ? "Вампир" : "Оборотень";
        private bool VampireForm => flatView && vampireNight && wolfForm && !ChangingShape && MoonIsUp;
        private bool IsMarkedMonster(Resident p) => p != null && (p == rivalTraveller || p == watchHunter ||
            p == localResident && carriesWolfMark || p == secondTraveller && otherPose.marked);

        private void PrepareMonsterRoosts()
        {
            for (int i = 0; i < RoostPositions.Length; i++)
            {
                Vector2 point = RoostPositions[i];
                for (int radius = 0; radius <= 24 && !roostOpen[i]; radius += 4)
                    for (int slice = 0; slice < 8 && !roostOpen[i]; slice++)
                    {
                        Vector2 candidate = point + (Vector2)(Quaternion.Euler(0,0,45*slice) * (Vector3.right*radius));
                        if (!CanStand(candidate)) continue;
                        roostOpen[i] = true;
                        roosts[i] = candidate;
                    }
            }
        }

        private int RoostAt(Vector2 point)
        {
            for (int i = 0; i < roosts.Length; i++)
                if (roostOpen[i] && (point-roosts[i]).sqrMagnitude <= RoostReach*RoostReach &&
                    OpenSegment(point,roosts[i])) return i;
            return -1;
        }

        private int ClosestRoost(Vector2 point)
        {
            int result = -1;
            float best = float.PositiveInfinity;
            for (int i = 0; i < roosts.Length; i++)
            {
                if (!roostOpen[i]) continue;
                float distance = (point-roosts[i]).sqrMagnitude;
                if (distance < best) { result = i; best = distance; }
            }
            return result;
        }

        private int NextRoost(int from, int current)
        {
            for (int offset = 1; offset <= roosts.Length; offset++)
            {
                int candidate = (Mathf.Max(0,current)+offset)%roosts.Length;
                if (candidate != from && roostOpen[candidate] && CanStand(roosts[candidate])) return candidate;
            }
            return -1;
        }

        private void HandleMonsterInput(Keyboard keys)
        {
            if (keys == null || !VampireForm || !ResidentCanAct(localResident)) return;
            int from = RoostAt(feet);
            if (from < 0)
            {
                if (keys.xKey.wasPressedThisFrame) ItemNotice("Подойдите к отмеченному месту взлёта");
                return;
            }
            if (batDestination < 0 || batDestination == from || keys.vKey.wasPressedThisFrame)
                batDestination = NextRoost(from,batDestination < 0 ? from : batDestination);
            if (!keys.xKey.wasPressedThisFrame || batDestination < 0) return;
            if (NetGuest) NetSendCommand(NetBatFlight,w=>w.Write((byte)batDestination));
            else StartBatFlight(batDestination);
        }

        private bool StartBatFlight(int destination)
        {
            if (!VampireForm) return false;
            bool started=LaunchBatFlight(localResident,destination,Time.timeSinceLevelLoad);
            if (started) action=null;
            return started;
        }

        private bool LaunchBatFlight(Resident actor,int destination,float time)
        {
            int from=RoostAt(actor.at);
            if (!ResidentCanAct(actor) || from < 0 || destination == from ||
                destination < 0 || destination >= roosts.Length || !roostOpen[destination] ||
                !CanStand(roosts[destination])) return false;
            var a=Owner(actor);
            if (a.flightReady > time) return false;
            a.flightStarted = time;
            a.flightUntil = time+BatFlightSeconds;
            a.flightReady = time+BatCooldown;
            a.flightTarget = roosts[destination];
            a.flightArrived = false;
            RememberCouncilWitness(actor,CouncilSight.Change);
            return true;
        }

        private bool HuntFromRoost(Resident hunter,Resident prey,float now)
        {
            if (!vampireNight || !hunterIsWolf || !MoonIsUp || prey==null ||
                (hunter.at-prey.at).sqrMagnitude<130*130) return false;
            int arrival=ClosestRoost(prey.at);
            return arrival>=0 && (roosts[arrival]-prey.at).sqrMagnitude<=150*150 &&
                LaunchBatFlight(hunter,arrival,now);
        }

        private bool IsBatFlying(Resident p) => p!=null && pocketOwners.TryGetValue(p,out var a) &&
            a.flightUntil > Time.timeSinceLevelLoad;

        private void AdvanceBatFlights(float now)
        {
            foreach (var p in residents)
            {
                if (!pocketOwners.TryGetValue(p,out var a) || a.flightUntil <= 0 || a.flightArrived ||
                    now-a.flightStarted < BatHandoff) continue;
                a.flightArrived=true;
                if (ResidentFallen(p) || IsWoundedResident(p) || !CanStand(a.flightTarget)) continue;
                p.at=a.lastStep=a.trailStep=a.flightTarget;
                if (p==localResident)
                {
                    feet=previousFeet=cameraFocus=p.at;
                    cameraVelocity=lead=leadVelocity=Vector2.zero;
                }
                if (NetAuthority)
                {
                    int peer=NetPeerOf(p);
                    if (peer>0) netUrgent.Add(peer);
                }
            }
        }

        private void DrawBatTravel(Resident person,float time)
        {
            var actor=Owner(person);
            if (!IsBatFlying(person) || !person.figure.enabled || !library.TryGetValue("BatFlight",out var drawing))
            {
                if (actor.flightInk) actor.flightInk.enabled=false;
                if (actor.flightShrouded)
                {
                    var restored=person.figure.color;
                    restored.a=actor.beforeFlightAlpha;
                    person.figure.color=restored;
                    actor.flightShrouded=false;
                }
                return;
            }

            var clip=drawing.Find("Flight");
            if (clip==null) return;
            float age=time-actor.flightStarted;
            float dissolve=actor.flightArrived ? 1-Ramp(1.04f,1.56f,age) : Ramp(.28f,.79f,age);
            var bodyColor=person.figure.color;
            if (!actor.flightShrouded) actor.beforeFlightAlpha=bodyColor.a;
            actor.flightShrouded=true;
            bodyColor.a=actor.beforeFlightAlpha*(1-dissolve);
            person.figure.color=bodyColor;

            float phase=actor.flightArrived ? Mathf.Clamp01((BatFlightSeconds-age)/(BatFlightSeconds-BatHandoff)) :
                Mathf.Clamp01(age/BatHandoff);
            var sprite=clip.At(Mathf.Min(clip.length-.001f,phase*clip.length));
            if (!actor.flightInk) actor.flightInk=Place("Стая у переправы",sprite,person.at,0,false);
            else SetDrawing(actor.flightInk,sprite);
            actor.flightInk.enabled=true;
            actor.flightInk.color=new Color(.89f,.83f,.96f,
                Ramp(.03f,.28f,age)*(1-Ramp(1.40f,BatFlightSeconds,age)));
            actor.flightInk.transform.localScale=Vector3.one*Mathf.Lerp(.63f,1.23f,phase);
            PoseFigure(actor.flightInk,person.at,Mathf.Lerp(3,18,phase),20);
        }

        private static readonly Vector2[] BatLensPaths = {
            new(-.82f,-.29f), new(.48f,-.66f), new(-.38f,.69f), new(.65f,.41f),
            new(.11f,-.48f), new(-.13f,.20f)
        };

        private void DrawMonsterMorph(Resident person, Drawing civilian, float amount, float time)
        {
            string direction=person.facing??"South";
            var body=amount<.48f ? civilian : library[MonsterDrawingName];
            var clip=body.Find("Idle"+direction) ?? body.Find("IdleSouth");
            SetDrawing(person.figure,clip.At(time));
            person.figure.flipX=false;
            var pigment=Color.Lerp(Color.white,
                vampireNight ? new Color(.46f,.29f,.43f) : new Color(.39f,.38f,.61f),
                Mathf.Sin(amount*Mathf.PI));
            person.figure.color=pigment;
            PoseFigure(person.figure,person.at,Mathf.Sin(amount*Mathf.PI)*2);
        }

        private static void DrawBatStamp(float x,float y,Color shade)
        {
            Bar(x-2,y-2,4,7,shade);
            for (int side=-1;side<=1;side+=2)
            {
                Bar(x+side*4-2,y-1,4,4,shade);
                Bar(x+side*7-2,y-3,4,4,shade);
                Bar(x+side*10-1,y-5,2,5,shade);
                Bar(x+side*2-1,y-4,2,2,HudGold);
            }
        }

        private void DrawBatLens()
        {
            if (!IsBatFlying(localResident) || !library.TryGetValue("BatSwoop",out var bat)) return;
            var clip=bat.Find("Flight");
            if (clip==null) return;
            float age=Time.timeSinceLevelLoad-Owner(localResident).flightStarted;
            if (age<.34f || age>1.49f) return;

            float w=Screen.width,h=Screen.height;
            var tint=GUI.color;
            var centre=new Vector2(w*.5f,h*.49f);
            float wipe=Ramp(.68f,.92f,age)*(1-Ramp(1.0f,1.42f,age));
            GUI.color=new Color(.033f,.026f,.058f,wipe*.96f);
            GUI.DrawTexture(new Rect(0,0,w,h),Texture2D.whiteTexture);
            for (int i=0;i<BatLensPaths.Length;i++)
            {
                float t=(age-.34f-i*.073f)/.57f;
                if (t<0 || t>=1) continue;
                Vector2 path=BatLensPaths[i];
                var point=centre+new Vector2(path.x*w,path.y*h)*(.10f+t*t*.76f);
                point.y+=Mathf.Sin(t*10+i*2)*h*.025f;
                float size=h*(.036f+t*t*(i==BatLensPaths.Length-1 ? 1.35f : .64f));
                var sprite=clip.At((age*1.26f+i*.095f)%clip.length);
                var source=sprite.textureRect;
                GUI.color=new Color(.81f,.76f,.89f,Mathf.Min(1,t*6)*(1-Ramp(.82f,1,t)));
                var uv=new Rect(source.x/sprite.texture.width,source.y/sprite.texture.height,
                    source.width/sprite.texture.width,source.height/sprite.texture.height);
                float height=size*source.height/source.width;
                GUI.DrawTextureWithTexCoords(new Rect(Mathf.Round(point.x-size*.5f),
                    Mathf.Round(point.y-height*.5f),Mathf.Round(size),Mathf.Round(height)),sprite.texture,uv);
            }
            GUI.color=tint;
        }

        private void DrawMonsterHud(float w,float h)
        {
            if (localResident==null || !pocketOwners.TryGetValue(localResident,out var a)) return;
            if (!OnlineMenuOpen && !CouncilActive && VampireForm)
            {
                float left=Mathf.Max(0,a.flightReady-Time.timeSinceLevelLoad);
                int from=RoostAt(feet);
                int next=batDestination>=0 && batDestination!=from ? batDestination : NextRoost(from,from);
                string hint=left>0 ? $"Стая · {Mathf.CeilToInt(left)} с" :
                    from>=0 && next>=0 ? "Перелёт · "+RoostNames[next] : "Стая · к метке на компасе";
                HudCenter(w*.5f,h-76,hint,HudMuted);
            }
        }

        private void DrawSunFlash()
        {
            if (localResident==null || !pocketOwners.TryGetValue(localResident,out var a)) return;
            float left=a.dazzledUntil-Time.timeSinceLevelLoad;
            if (left<=SunSlowSeconds-SunFlashSeconds) return;
            var tint=GUI.color;
            float age=SunSlowSeconds-left;
            GUI.color=new Color(1,.97f,.87f,.90f*(1-Ramp(.22f,SunFlashSeconds,age)));
            GUI.DrawTexture(new Rect(0,0,Screen.width,Screen.height),Texture2D.whiteTexture);
            GUI.color=tint;
        }

        private void NetWriteMonsterBody(BinaryWriter w,Resident p,bool visible,bool own,float time)
        {
            var a=Owner(p);
            bool flying=visible && IsBatFlying(p);
            w.Write(flying);
            if (flying) { w.Write(time-a.flightStarted); w.Write(a.flightArrived); }
            if (own) { w.Write(NetLeft(a.flightReady,time)); w.Write(NetLeft(a.dazzledUntil,time)); }
        }

        private void NetReadMonsterBody(BinaryReader r,Resident p,bool own,float time,Vector2 position)
        {
            var a=Owner(p);
            bool flying=r.ReadBoolean();
            if (flying)
            {
                a.flightStarted=time-r.ReadSingle();
                a.flightUntil=a.flightStarted+BatFlightSeconds;
                bool arrived=r.ReadBoolean();
                if (arrived && !a.flightArrived)
                {
                    p.at=position;
                    if (own)
                    {
                        feet=previousFeet=cameraFocus=predictedGround=position;
                        cameraVelocity=lead=leadVelocity=displayCorrection=Vector2.zero;
                    }
                    else
                    {
                        int id=NetResidentId(p);
                        if (id>0 && id<networkGaits.Length) networkGaits[id]=null;
                        PoseFigure(p.figure,p.at);
                    }
                }
                a.flightArrived=arrived;
            }
            else { a.flightUntil=0; a.flightArrived=false; }
            if (own)
            {
                a.flightReady=time+r.ReadSingle();
                a.dazzledUntil=time+r.ReadSingle();
            }
            else
            {
                a.flightReady=0;
                a.dazzledUntil=0;
            }
        }
    }
}
