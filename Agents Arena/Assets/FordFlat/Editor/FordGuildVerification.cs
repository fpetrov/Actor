using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using Object = UnityEngine.Object;

namespace Actor.Presentation.FordFlat.Editor
{
    [InitializeOnLoad]
    public static class FordGuildVerification
    {
        const string Pending = "FordGuildVerification.Running";
        static FordVillage village;
        static Keyboard keys;
        static Mouse mouse;
        static IEnumerator scenario;
        static int frame;
        static double nextEntry;
        static string output;
        static readonly List<string> results = new();
        static readonly List<string> failures = new();
        const BindingFlags Member = BindingFlags.NonPublic | BindingFlags.Public | BindingFlags.Instance;

        static FordGuildVerification() => EditorApplication.update += Tick;

        public static void Run()
        {
            EditorSceneManager.OpenScene(FordFlatBuild.Scene);
            if (!Application.isBatchMode) EditorApplication.ExecuteMenuItem("Window/General/Game");
            SessionState.SetBool(Pending,true);

        }

        static void OnLog(string message,string trace,LogType level)
        {
            if (level == LogType.Exception || level == LogType.Error || level == LogType.Assert)
                failures.Add(message);
        }

        static void Tick()
        {
            if (!SessionState.GetBool(Pending,false)) return;
            if (!EditorApplication.isPlaying)
            {
                if (!EditorApplication.isPlayingOrWillChangePlaymode && !EditorApplication.isCompiling &&
                    !EditorApplication.isUpdating && EditorApplication.timeSinceStartup >= nextEntry)
                {
                    nextEntry=EditorApplication.timeSinceStartup+5;
                    EditorApplication.EnterPlaymode();
                }
                return;
            }
            if(frame==Time.frameCount || Time.frameCount < 6) return;
            frame=Time.frameCount;
            try
            {
                if (scenario == null)
                {
                    Application.logMessageReceived += OnLog;
                    string[] args = Environment.GetCommandLineArgs();
                    int i = Array.IndexOf(args,"-fordCouncilProof");
                    if (i < 0) i = Array.IndexOf(args,"-fordOnlineProof");
                    if (i < 0) i = Array.IndexOf(args,"-fordMarketProof");
                    if (i < 0) i = Array.IndexOf(args,"-fordJobsProof");
                    if (i < 0) i = Array.IndexOf(args,"-fordGuildProof");
                    output = Path.GetFullPath(i<0 ? "../build/ford-guild/proof" : args[i+1]);
                    Directory.CreateDirectory(output);
                    scenario=Exercise();
                }
                if (failures.Count>0) throw new InvalidDataException(string.Join("\n",failures));
                if (scenario.MoveNext()) return;
                File.WriteAllLines(Path.Combine(output,"checks.txt"),results);
                Finish(0);
            }
            catch (Exception e)
            {
                Application.logMessageReceived -= OnLog;
                Debug.LogError("FORD_GUILD_ERROR " + e);
                Finish(1);
            }
        }

        static void Finish(int code)
        {
            SessionState.SetBool(Pending,false);
            Application.logMessageReceived -= OnLog;
            if (keys!=null) InputSystem.RemoveDevice(keys);
            if (mouse!=null) InputSystem.RemoveDevice(mouse);
            EditorApplication.Exit(code);
        }

        static void Record(string text) { results.Add(text); Debug.Log("FORD_GUILD_CHECK "+text); }
        static void Check(bool passed,string text)
        {
            if (!passed) throw new InvalidDataException(text);
            Record(text);
        }
        static object Get(object host,string name) => host.GetType().GetField(name,Member)?.GetValue(host) ??
            host.GetType().GetProperty(name,Member)?.GetValue(host);
        static void Set(object host,string name,object value) => host.GetType().GetField(name,Member).SetValue(host,value);
        static object Call(string name,params object[] args) => typeof(FordVillage).GetMethod(name,Member).Invoke(village,args);
        static object V(string member) => Get(village,member);
        static void Press(params Key[] pressed) => InputSystem.QueueStateEvent(keys,new KeyboardState(pressed));
        static IEnumerator Tap(Key key)
        {
            Press(key); yield return null; yield return null;
            Press(); yield return null; yield return null;
        }
        static IEnumerator Picture(string name)
        {
            if (Application.isBatchMode) yield break;
            string path=Path.Combine(output,name+".png");
            ScreenCapture.CaptureScreenshot(path);
            for (int i=0;i<100 && !File.Exists(path);i++) yield return null;
            if (!File.Exists(path)) throw new IOException("Game View capture "+path);
        }
        static void Stand(Vector2 point)
        {
            foreach(var name in new[]{"feet","previousFeet","cameraFocus"}) Set(village,name,point);
            foreach(var name in new[]{"cameraVelocity","lead","leadVelocity"}) Set(village,name,Vector2.zero);
        }

        static IEnumerator Exercise()
        {
            Application.runInBackground=true;
            Time.captureDeltaTime=1f/30;
            InputSystem.settings=Object.Instantiate(InputSystem.settings);
            InputSystem.settings.editorInputBehaviorInPlayMode=InputSettings.EditorInputBehaviorInPlayMode.AllDeviceInputAlwaysGoesToGameView;
            InputSystem.settings.backgroundBehavior=InputSettings.BackgroundBehavior.IgnoreFocus;
            keys=InputSystem.AddDevice<Keyboard>(); keys.MakeCurrent();
            mouse=InputSystem.AddDevice<Mouse>(); mouse.MakeCurrent();
            village=Object.FindAnyObjectByType<FordVillage>();
            IEnumerator run;
            if (Array.IndexOf(Environment.GetCommandLineArgs(),"-fordMarketProof") >= 0)
            {
                village.VerifyVillageMarket(Record);
                if (Array.IndexOf(Environment.GetCommandLineArgs(), "-vigilOffers") >= 0)
                    File.WriteAllText(Path.Combine(output, "offers.json"), village.VerifyVigilOffers(Record));
                if (Array.IndexOf(Environment.GetCommandLineArgs(), "-vigilAdvice") >= 0)
                    File.WriteAllText(Path.Combine(output, "advice.json"), village.VerifyOfferAdvice(Record));
                run = village.VerifyVillageMarketInput(Record);
                while (run.MoveNext()) yield return null;
                yield break;
            }
            if (Array.IndexOf(Environment.GetCommandLineArgs(),"-fordJobsProof") >= 0)
            {
                if (Array.IndexOf(Environment.GetCommandLineArgs(), "-vigilTransit") >= 0)
                    File.WriteAllText(Path.Combine(output, "transit.json"), village.VigilTravelMatrix(Record));
                village.VerifyVillageJobs(Record);
                File.WriteAllText(Path.Combine(output, "rules.json"), village.SceneHandbook());
                yield break;
            }
            if (Array.IndexOf(Environment.GetCommandLineArgs(),"-fordOnlineProof") >= 0)
            {
                run=FordVillage.VerifyOnlineProjection(Record);
                while (run.MoveNext()) yield return null;
                yield break;
            }
            if (Array.IndexOf(Environment.GetCommandLineArgs(),"-fordCouncilProof") >= 0)
            {
                run=FordCouncilVerification.Check(village,keys,mouse,Record,output);
                while (run.MoveNext()) yield return null;
                yield break;
            }
            CheckEmptyStart("Fresh village");
            run=Picture("01-square"); while(run.MoveNext()) yield return null;
            run=VerifyVillageChart(); while(run.MoveNext()) yield return null;
            run=Tap(Key.F1); while(run.MoveNext()) yield return null;
            Check((bool)V("HudConsumesInput"),"F1 opens control sheet");
            run=Picture("02-controls"); while(run.MoveNext()) yield return null;
            run=Tap(Key.Escape); while(run.MoveNext()) yield return null;
            Check(!(bool)V("HudConsumesInput"),"Esc returns control to village");
            Call("AwardItem",FordItem.Oil,1);
            Call("AwardItem",FordItem.Bread,1);
            run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            Check((int)V("ActiveSlot")==0,"Digit 1 equips the first occupied pocket");
            run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            Check((int)V("ActiveSlot")==-1,"Pressing the same key frees both hands");
            run=Tap(Key.E); while(run.MoveNext()) yield return null;
            for(int i=0;i<15;i++) yield return null;
            Check(Mathf.Abs((float)V("viewAngle")-45)<.01f,"Compass camera turns 45 degrees");
            run=Tap(Key.Q); while(run.MoveNext()) yield return null;
            for(int i=0;i<15;i++) yield return null;
            Stand((Vector2)V("CraftWaypoint")); yield return null;
            run=Tap(Key.G); while(run.MoveNext()) yield return null;
            Check((bool)V("CraftOpen"),"G opens the lamplighter's worktable in the world");
            run=Picture("03-lamplighter"); while(run.MoveNext()) yield return null;
            run=Tap(Key.Escape); while(run.MoveNext()) yield return null;
            if (Array.IndexOf(Environment.GetCommandLineArgs(),"-fordGuildPreview")>=0) yield break;
            if (Application.isBatchMode)
            {
                run=FordHudVerification.Check(village,keys,mouse,Record);
                while (run.MoveNext()) yield return null;
                run=FordCraftVerification.Check(village,keys,Record);
                while (run.MoveNext()) yield return null;
                village.VerifySatchelScenarios(Record);
                run=WarmHandsAtTorch(); while(run.MoveNext()) yield return null;
            }
            run=WatchAndSeats(); while(run.MoveNext()) yield return null;
            if (Application.isBatchMode) { run=TestDuel(); while(run.MoveNext()) yield return null; }
            Check(failures.Count==0,"No exception or runtime error during gameplay scenarios");
        }

        static bool EmptyPockets()
        {
            if ((int)V("ActiveSlot")!=-1) return false;
            for (int i=0;i<5;i++)
                if ((int)Call("CountAt",i)!=0 || (FordItem)Call("ItemAt",i)!=FordItem.None) return false;
            return true;
        }

        static void CheckEmptyStart(string stage)
        {
            Check(EmptyPockets() && ((IList)V("looseItems")).Count==0,
                stage+" starts with empty hands, five empty pockets and no loose items");
        }

        static IEnumerator VerifyVillageChart()
        {
            var type = typeof(FordVillage);
            object Geometry(string name, params object[] args) =>
                type.GetMethod(name, BindingFlags.NonPublic | BindingFlags.Static).Invoke(null, args);
            float scale = (float)type.GetProperty("HudScale", BindingFlags.NonPublic | BindingFlags.Static).GetValue(null);
            float w = Screen.width / scale, h = Screen.height / scale;
            IEnumerator Click(Vector2 gui)
            {
                mouse.MakeCurrent();
                var screen = new Vector2(gui.x * scale, (h - gui.y) * scale);
                InputSystem.QueueStateEvent(mouse, new MouseState { position = screen }.WithButton(MouseButton.Left));
                yield return null; yield return null;
                InputSystem.QueueStateEvent(mouse, new MouseState { position = screen });
                yield return null; yield return null;
            }

            var run = Click(((Rect)Geometry("ChartDial", w)).center);
            while (run.MoveNext()) yield return null;
            Check((bool)V("hudChart") && (bool)V("HudConsumesInput"), "Clicking the round dial opens the village map and blocks world input");
            var places = (IList)V("chartPlaces");
            Check(places.Count >= 20, "The chart includes field stops, workshops, the witch and the engineer");
            var window = (Rect)Geometry("ChartWindow", w, h);
            var picture = (Rect)Geometry("ChartPicture", window);
            var details = (Rect)Geometry("ChartDetails", window);
            var engineer = V("engineerKeeper");
            var counter = (Vector2)Get(engineer, "counter");
            run = Click((Vector2)Call("ChartPoint", picture, counter));
            while (run.MoveNext()) yield return null;
            Check(ReferenceEquals(Get(places[(int)V("chartSelection")], "market"), engineer), "Clicking the engineer's marker opens the matching recipe catalog");
            int rows = (int)Geometry("ChartOfferRows", details);
            int offers = ((Array)Get(engineer, "wares")).Length;
            run = Click(((Rect)Geometry("ChartOfferRow", details, 1)).center);
            while (run.MoveNext()) yield return null;
            Check((int)V("chartOffer") == 1, "A recipe can be inspected without buying or crafting anything");
            if (rows < offers)
            {
                run = Click(((Rect)Geometry("ChartOfferArrow", details, true)).center);
                while (run.MoveNext()) yield return null;
                Check((int)V("chartOffer") == rows, "The recipe catalog can be paged in a smaller window");
            }
            run = Click(((Rect)Geometry("ChartPinButton", details)).center);
            while (run.MoveNext()) yield return null;
            Check(V("chartPin") is Vector2 pin && pin == counter, "Pinning a landmark puts its actual world position on the compass");
            run = Picture("02a-village-chart"); while (run.MoveNext()) yield return null;
            run = Click(((Rect)Geometry("ChartPinButton", details)).center);
            while (run.MoveNext()) yield return null;
            Check(V("chartPin") == null, "Clicking the pin button again removes the marker");
            run = Tap(Key.F6); while (run.MoveNext()) yield return null;
            Check(!(bool)V("HudConsumesInput"), "F6 closes the chart and returns control to the village");
            run = Tap(Key.F6); while (run.MoveNext()) yield return null;
            Check((bool)V("hudChart"), "F6 opens the same village map");
            run = Tap(Key.Escape); while (run.MoveNext()) yield return null;
            Check(!(bool)V("HudConsumesInput"), "Esc closes the map");
        }

        static IEnumerator WatchAndSeats()
        {
            var spawn=village.GetComponent<FordFlatVillage>();
            Vector2 square=(Vector2)Get(spawn,"StartAt");
            Vector2 patch=square;
            for(int i=0;i<24;i++)
            {
                var probe=square+new Vector2(64+i%6*8,(i/6)*8);
                if ((bool)Call("OpenSegment",probe,probe+Vector2.right*25) &&
                    (bool)Call("OpenSegment",probe,probe+Vector2.up*15)) { patch=probe; break; }
            }
            Stand(patch); yield return null;
            object first=V("localResident");
            IEnumerator run;
            Call("ResetSatchelRound");
            CheckEmptyStart("Reset after earning items");
            Call("AwardItem",FordItem.WispSalt,2);
            Set(village,"worldHeading",Vector2.right);
            run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            run=Tap(Key.B); while(run.MoveNext()) yield return null;
            Check((int)Call("ItemCount",FordItem.WispSalt)==1,"First traveller drops one salt from a stack with B");
            run=Tap(Key.F2); while(run.MoveNext()) yield return null;
            object second=V("localResident");
            Check(first!=second && ReferenceEquals(first,V("secondTraveller")),"First F2 immediately transfers control to an independent traveller");
            Check(EmptyPockets(),"A new companion has no free supplies");
            run=Tap(Key.Z); while(run.MoveNext()) yield return null;
            Check((int)Call("ItemCount",FordItem.WispSalt)==1,"Second traveller picks up exactly the first traveller's dropped salt");
            run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            var saltUser=Call("Owner",second);
            for(int i=0;i<12 && !ReferenceEquals(Get(saltUser,"focus"),first);i++)
            { run=Tap(Key.V); while(run.MoveNext()) yield return null; }
            run=Tap(Key.X); while(run.MoveNext()) yield return null;
            Check(ReferenceEquals(Get(Call("Owner",first),"markedBy"),second) &&
                (int)Call("ItemCount",FordItem.WispSalt)==0,"Second traveller uses the shared relic on the first through the real focus/action bindings");
            run=Tap(Key.F2); while(run.MoveNext()) yield return null;
            Check(ReferenceEquals(first,V("localResident")) && (int)Call("ItemCount",FordItem.WispSalt)==1 &&
                (int)V("SatchelStatusCount")>0,"F2 returns to the original satchel and active tracking debuff");
            Vector2 origin=(Vector2)Get(second,"at");
            Press(Key.K); for(int i=0;i<6;i++) yield return null;
            Press(); yield return null; yield return null;
            Check(Vector2.Distance(origin,(Vector2)Get(second,"at"))>3,"IJKL moves the second resident independently");
            run=Picture("04a-marked-resident"); while(run.MoveNext()) yield return null;
            var leftAt=(Vector2)Get(second,"at");
            Stand(square+new Vector2(0,200)); yield return null;
            run=Tap(Key.F2); while(run.MoveNext()) yield return null;
            Check(Vector2.Distance(leftAt,(Vector2)V("feet"))<.2f,"Switching at a distance preserves each character's world position");
            run=Picture("04-two-travellers"); while(run.MoveNext()) yield return null;
            // Start a fresh watch through the player's F3 binding, including the scene reload.
            run=Tap(Key.F3); while(run.MoveNext()) yield return null;
            for (int i=0;i<90;i++)
            {
                var fresh=Object.FindAnyObjectByType<FordVillage>();
                if (fresh && !ReferenceEquals(village,fresh) && (bool)Get(fresh,"WatchRunning")) { village=fresh; break; }
                yield return null;
            }
            Check((bool)V("WatchRunning") && V("watchHunter")!=null && V("secondTraveller")!=null,"New watch preserves both seats and assigns a disguised resident");
            CheckEmptyStart("New watch");
            float sim=Time.timeSinceLevelLoad;
            for(int i=0;i<1800 && (int)V("hunterRunes")<3;i++) Call("StepWatchHunter",sim+=.1f,.1f);
            Check((int)V("hunterRunes")==3,"Autonomous disguised wolf reaches and depletes three actual altars");
            Set(village,"timeOfDay",.80f);
            for(int i=0;i<1200 && !AnyWound();i++) Call("StepWatchHunter",sim+=.1f,.1f);
            Check((bool)V("hunterIsWolf") && AnyWound(),"Wolf transforms at night, navigates to a resident and wounds them");
            Set(village, "watchJobs", 3);
            Call("ResolveWatchDawn");
            Check((bool)V("WatchRunning") && (int)V("watchDay") == 2 && (int)V("watchJobs") == 3,
                "A civilian death leaves survivors in play and preserves completed work");
            run=Picture("05-dawn"); while(run.MoveNext()) yield return null;
            var monster = V("watchHunter");
            Set(Call("Owner", monster), "repels", 2);
            Call("CheckWatchVictory");
            Call("ResolveWatchDawn");
            Check((bool)V("WatchRunning") && (int)V("watchDay") == 3 && (int)V("watchJobs") == 3,
                "Completed work and two successful restraints do not end the watch");
            Call("ApplyPatrolWound", monster);
            Call("ResolveWatchDawn");
            Check(V("vigil").ToString() == "VillageWins" && (string)V("watchResult") == "Монстр погиб от ранения дружины",
                "The village wins when a patrol wound kills the monster at dawn");
        }

        static IEnumerator WarmHandsAtTorch()
        {
            float clock=(float)V("timeOfDay");
            Vector2 original=(Vector2)V("feet");
            var torches=(IList)V("torches"); object fire=torches[0];
            bool wasLit=(bool)Get(fire,"lit");
            var root=(Vector2)(Vector2Int)Get(fire,"position");
            Vector2 approach=root;
            for(int i=0;i<16;i++)
            {
                float a=i*Mathf.PI*.125f;
                var at=root+18*new Vector2(Mathf.Cos(a),Mathf.Sin(a));
                if((bool)Call("CanStand",at)) { approach=at; break; }
            }
            Call("SetTorchLit",fire,true);
            Stand(approach); Set(village,"timeOfDay",.82f); yield return null;
            Call("AwardItem",FordItem.Bread,1);
            IEnumerator run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            int count=(int)Call("ItemCount",FordItem.Bread);
            Check((int)V("ActiveSlot")==0 && count==1,"Before warming the traveller holds the loaf");
            for(int i=0;i<120 && (float)Get(V("localResident"),"waitAtFire")<2.81f;i++) yield return null;
            var owner=Call("Owner",V("localResident"));
            Check((float)Get(V("localResident"),"waitAtFire")>=2.8f && (int)V("ActiveSlot")==-1 &&
                (int)Call("ItemCount",FordItem.Bread)==count && !(Get(owner,"hand") as SpriteRenderer).enabled,
                "Standing beside a real burning torch starts the warming pose and stows the loaf without consuming it");
            Vector2 away=original;
            for(int i=0;i<16;i++)
            {
                float a=i*Mathf.PI*.125f;
                var at=root+55*new Vector2(Mathf.Cos(a),Mathf.Sin(a));
                if((bool)Call("CanStand",at) && Call("HeatAt",at)==null) { away=at; break; }
            }
            Stand(away); yield return null; yield return null;
            run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            Check((int)V("ActiveSlot")==0,"Leaving the fire allows re-equipping the same loaf");
            run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            Call("SetTorchLit",fire,wasLit);
            Stand(original); Set(village,"timeOfDay",clock);
        }

        static IEnumerator TestDuel()
        {
            Press(Key.LeftShift,Key.F3); yield return null; yield return null;
            Press(); yield return null; yield return null;
            var fresh=Object.FindAnyObjectByType<FordVillage>();
            for (int i=0;i<90 && (!fresh || ReferenceEquals(village,fresh) || !(bool)Get(fresh,"WatchRunning"));i++)
            { yield return null; fresh=Object.FindAnyObjectByType<FordVillage>(); }
            village=fresh;
            Check(V("watchHunter")==null && V("rivalTraveller")!=null && !AnyWound(),"Shift+F3 starts a clean watch with one human carrying the curse");
            CheckEmptyStart("Duel");
            IEnumerator run;
            if (!(bool)village.carriesWolfMark) { run=Tap(Key.F2); while(run.MoveNext()) yield return null; }
            var wolf=V("localResident");
            for(int n=0;n<3;n++)
            {
                var stones=(IList)V("stones");
                int index=-1;
                for(int j=0;j<stones.Count;j++) if(Get(stones[j],"phase").ToString()=="Charged") { index=j; break; }
                if(index<0) throw new InvalidDataException("Missing charged altar");
                var sites=(Array)Get(V("wildMap"),"sites");
                var at=(Vector2)Get(sites.GetValue(index),"Point");
                Stand(at+Vector2.up*11);
                run=Tap(Key.Space); while(run.MoveNext()) yield return null;
            }
            Check((int)V("runeCount")==3,"The cursed human collects three different runes through Space");
            run=Tap(Key.F2); while(run.MoveNext()) yield return null;
            Check(!village.carriesWolfMark && (int)V("runeCount")==0,"Human partners maintain distinct runes and hidden sides after switching");
            run=Tap(Key.F2); while(run.MoveNext()) yield return null;
            run=Tap(Key.T); while(run.MoveNext()) yield return null;
            Check(!(bool)V("wolfForm") && (int)V("runeCount")==3,"Three runes cannot transform the cursed traveller in daylight");
            // Jump past the random patrol call. Its cutscene owns the keyboard
            // during dusk and has its own FordPatrolVerification suite.
            Set(village,"timeOfDay",.85f);
            run=Tap(Key.T); while(run.MoveNext()) yield return null;
            for(int i=0;i<140 && (bool)V("ChangingShape");i++) yield return null;
            Check((bool)V("wolfForm") && !(bool)V("ChangingShape") && (int)V("runeCount")==0,"T transforms the human at night and consumes the seal");
            var square=(Vector2)Get(village.GetComponent<FordFlatVillage>(),"StartAt");
            Vector2 left=square,right=square;
            for(int i=0;i<100;i++)
            {
                left=square+new Vector2(i%10*10-50,i/10*10);
                right=left+Vector2.right*50;
                if((bool)Call("OpenSegment",left,right)) break;
            }
            Set(V("secondTraveller"),"at",right);
            Stand(left); yield return null;
            run=Tap(Key.F2); while(run.MoveNext()) yield return null;
            Call("AwardItem",FordItem.Crossbow,1); Call("AwardItem",FordItem.Bolt,3);
            run=Tap(Key.Digit1); while(run.MoveNext()) yield return null;
            var holder=Call("Owner",V("localResident"));
            for(int i=0;i<12 && !ReferenceEquals(Get(holder,"focus"),wolf);i++)
            {run=Tap(Key.V); while(run.MoveNext()) yield return null;}
            Check(ReferenceEquals(Get(holder,"focus"),wolf),"A second human can deliberately focus a transformed human player");
            run=Tap(Key.X); while(run.MoveNext()) yield return null;
            for(int i=0;i<30 && (int)Call("WolfRepels",wolf)==0;i++) yield return null;
            Check((int)Call("WolfRepels",wolf)==1,"A bolt aimed by the second human stops the wolf");
            for(int i=0;i<170 && (bool)Call("IsSnaredResident",wolf);i++) yield return null;
            run=Tap(Key.X); while(run.MoveNext()) yield return null;
            for(int i=0;i<30 && (int)Call("WolfRepels",wolf)<2;i++) yield return null;
            Check((int)Call("WolfRepels",wolf)==2 && (bool)V("WatchRunning"),
                "Two crossbow hits immobilize the wolf and the watch continues");
            Call("AwardItem",FordItem.AshSeal,1);
            int sealSlot=Array.FindIndex(new[]{0,1,2,3,4},slot=>(FordItem)Call("ItemAt",slot)==FordItem.AshSeal);
            Check(sealSlot>=0,"The villager has a seal in the satchel");
            Vector2 wolfAt=(Vector2)Get(wolf,"at");
            for(int i=0;i<16;i++)
            {
                float angle=i*Mathf.PI/8;
                Vector2 near=wolfAt+new Vector2(Mathf.Cos(angle),Mathf.Sin(angle))*12;
                if(!(bool)Call("OpenSegment",near,wolfAt)) continue;
                Stand(near); break;
            }
            yield return null;
            run=Tap((Key)((int)Key.Digit1+sealSlot)); while(run.MoveNext()) yield return null;
            for(int i=0;i<12 && !ReferenceEquals(Get(holder,"focus"),wolf);i++)
            {run=Tap(Key.V); while(run.MoveNext()) yield return null;}
            Check((int)V("ActiveSlot")==sealSlot && ReferenceEquals(Get(holder,"focus"),wolf),
                "The villager closes in and aims the ash seal at the restrained wolf");
            run=Tap(Key.X); while(run.MoveNext()) yield return null;
            Check(V("vigil").ToString()=="VillageWins" && (string)V("watchResult")=="Монстр погиб от пепельной печати",
                "Killing the wolf with the ash seal gives the village the win");
        }

        static bool AnyWound()
        {
            foreach(var resident in (IEnumerable)V("residents"))
                if ((bool)Call("IsWoundedResident",resident)) return true;
            return false;
        }
    }
}
