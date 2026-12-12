using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Actor.Presentation.FordFlat.Editor
{
    [InitializeOnLoad]
    public static class FordMonsterVerification
    {
        private const string Pending="FordMonsterVerification.Active";
        private const BindingFlags Fields=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
        static FordMonsterVerification() => EditorApplication.update+=Check;
        public static void Run()
        {
            EditorSceneManager.OpenScene(FordFlatBuild.Scene);
            SessionState.SetBool(Pending,true);
            EditorApplication.delayCall+=EditorApplication.EnterPlaymode;
        }

        private static object Read(object host,string name) =>
            host.GetType().GetField(name,Fields)?.GetValue(host) ?? host.GetType().GetProperty(name,Fields)?.GetValue(host);
        private static void Write(object host,string name,object value) => host.GetType().GetField(name,Fields).SetValue(host,value);
        private static object Invoke(object host,string name,params object[] args) =>
            host.GetType().GetMethod(name,Fields).Invoke(host,args);
        private static void Expect(bool condition,string title)
        {
            if (!condition) throw new InvalidOperationException(title);
            Debug.Log("FORD_MONSTER_CHECK "+title);
        }

        private static void Check()
        {
            if (!SessionState.GetBool(Pending,false) || !EditorApplication.isPlaying || Time.frameCount < 15) return;
            SessionState.SetBool(Pending,false);
            try
            {
                Exercise(UnityEngine.Object.FindAnyObjectByType<FordVillage>());
                EditorApplication.Exit(0);
            }
            catch (Exception ex) { Debug.LogException(ex); EditorApplication.Exit(1); }
        }

        private static void Exercise(FordVillage village)
        {
            var atlas=(Dictionary<string,FordVillage.Drawing>)Read(village,"library");
            foreach (var name in new[]{"Werewolf","Vampire"})
                foreach (var view in new[]{"North","East","South","West"})
                    foreach (var action in new[]{"Idle","Run","Lunge"})
                        Expect(atlas[name].Find(action+view)?.frames.Length >= 4,name+" "+action+view);
            foreach (var name in new[]{"Werewolf","Vampire","Engineer","Witch"})
                foreach (var view in new[]{"North","East","South","West"})
                    foreach (var action in new[]{"Cold","Warm"})
                    {
                        var winter=atlas[name+"Winter"].Find(action+view);
                        Expect(winter != null && winter.length > 0 && winter.At(.5f) &&
                               atlas[name].Find("Idle"+view).frames.Contains(winter.At(.5f)),
                               name+" "+action+view+" retains the correct winter appearance");
                    }
            Expect(atlas["BatFlight"].Find("Flight").frames.Length>=8 && atlas["BatSwoop"].Find("Flight").frames.Length>=5,
                "both world and camera swarms contain animated cels");

            var open=(bool[])Read(village,"roostOpen");
            var roost=(Vector2[])Read(village,"roosts");
            Expect(open.Count(x=>x)==roost.Length,"all five roosts have valid ground");
            for (int i=0;i<roost.Length;i++)
                Expect((bool)Invoke(village,"CanStand",roost[i]) && (int)Invoke(village,"RoostAt",roost[i])==i,"walkable roost "+i);

            var me=Read(village,"localResident");
            var p=Invoke(village,"Owner",me);
            Write(village,"vampireNight",true); Write(village,"wolfForm",true); Write(village,"morph",1f);
            Write(village,"timeOfDay",.5f);
            Write(village,"feet",roost[0]); Write(me,"at",roost[0]);
            Expect(!(bool)Invoke(village,"StartBatFlight",1),"flight is denied in daylight");
            Write(village,"timeOfDay",.84f);
            Expect(!(bool)Invoke(village,"StartBatFlight",0),"flight cannot target its own roost");
            Expect((bool)Invoke(village,"StartBatFlight",1),"flight starts between separated roosts");
            float start=(float)Read(p,"flightStarted");
            Invoke(village,"AdvanceBatFlights",start+.40f);
            Expect((Vector2)Read(me,"at")==roost[0] && !(bool)Invoke(village,"ResidentCanAct",me),"departure holds the actor until the lens wipe");
            Invoke(village,"AdvanceBatFlights",start+1f);
            Expect((Vector2)Read(me,"at")==roost[1] && (Vector2)Read(village,"cameraFocus")==roost[1],"handoff lands on the server-approved ground and moves the camera");
            Expect((float)Read(p,"flightReady")-start>=40f,"flight cooldown is committed on takeoff");
            Write(p,"flightUntil",0f);
            Expect(!(bool)Invoke(village,"StartBatFlight",0),"cooldown prevents a return flight");

            Write(village,"vampireNight",false); Write(village,"carriesWolfMark",true);
            Expect((bool)Invoke(village,"CanSeeScent",me),"werewolf sees footprints while transformed at night");
            Write(village,"wolfForm",false);
            Expect(!(bool)Invoke(village,"CanSeeScent",me),"human form cannot see the hunting trail");
            Write(village,"morph",0f);
            var others=(IList)Read(village,"residents");
            var target=others.Cast<object>().First(other=>other!=me);
            Write(target,"at",roost[1]+Vector2.right*9);
            var targetState=Invoke(village,"Owner",target);
            var bag=Read(p,"bag");

            void Equip(FordItem item)
            {
                Expect((int)Invoke(bag,"Add",item,1)==1,"carry "+item);
                for (int i=0;i<5;i++)
                    if ((FordItem)Invoke(bag,"Item",i)==item) { Invoke(bag,"RestoreSelection",i); break; }
                Write(p,"focus",target);
            }
            Equip(FordItem.MirrorCharm); Invoke(village,"UseActiveItem");
            Expect((int)Invoke(bag,"Total",FordItem.MirrorCharm)==0 && ((string)Read(village,"runeMessage")).Contains("человеческое"),
                "mirror consumes the charm and reports a civilian");
            Equip(FordItem.SunPowder); Invoke(village,"UseActiveItem");
            Expect((int)Invoke(bag,"Total",FordItem.SunPowder)==0 && !(bool)Invoke(village,"ResidentCanAct",target),"sun powder spends a charge and stuns the correct target");
            Write(targetState,"dazzledUntil",Time.timeSinceLevelLoad+2);
            Expect((float)Invoke(village,"ResidentMovementScale",target)<.65f,"recovered target still has a movement penalty");
            Equip(FordItem.AshSeal); Invoke(village,"UseActiveItem");
            Expect((int)Invoke(bag,"Total",FordItem.AshSeal)==0 && (bool)Invoke(village,"ResidentFallen",target),"ash seal spends its charge and resolves a single death");
            Debug.Log("FORD_MONSTERS_VERIFIED");
        }
    }
}
