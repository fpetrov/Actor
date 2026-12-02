using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;

namespace Actor.Presentation.FordFlat.Editor
{
    public static class FordCraftVerification
    {
        // Runs in a started Ford scene. The scenario reads stations and the painted puzzle clues;
        // all attempts, mistakes, cancellations and completions are real Input System key events.
        public static IEnumerator Check(FordVillage village, Keyboard keyboard, Action<string> report)
        {
            var steps = new Stack<IEnumerator>();
            steps.Push(Play(village,keyboard,report));
            while (steps.Count>0)
            {
                var top=steps.Peek();
                if (!top.MoveNext()) { steps.Pop(); continue; }
                if (top.Current is IEnumerator child) steps.Push(child);
                else yield return top.Current;
            }
        }

        const BindingFlags Members = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        static object FieldOwner(object owner,string name) => owner.GetType().GetField(name,Members)!=null ? owner :
            owner.GetType().GetField("work",Members).GetValue(owner);
        static object Field(object owner,string name)
        {
            owner=FieldOwner(owner,name);
            return owner.GetType().GetField(name,Members).GetValue(owner);
        }
        static void Set(object owner,string name,object value)
        {
            owner=FieldOwner(owner,name);
            owner.GetType().GetField(name,Members).SetValue(owner,value);
        }
        static T Property<T>(object owner,string name) => (T)owner.GetType().GetProperty(name,Members).GetValue(owner);
        static object Invoke(object owner,string name,params object[] args) => owner.GetType().GetMethod(name,Members).Invoke(owner,args);
        static void Assert(bool ok,string cause) { if (!ok) throw new InvalidDataException(cause); }
        static void Hold(Keyboard keyboard,params Key[] keys) => InputSystem.QueueStateEvent(keyboard,new KeyboardState(keys));
        static IEnumerator Tap(Keyboard keyboard,Key key)
        {
            Hold(keyboard,key); yield return null;
            Hold(keyboard); yield return null;
        }
        static void Stand(FordVillage village,Vector2 at)
        {
            foreach (var field in new[]{"feet","previousFeet","cameraFocus"}) Set(village,field,at);
            foreach (var field in new[]{"cameraVelocity","lead","leadVelocity"}) Set(village,field,Vector2.zero);
        }

        static int Stock(FordVillage village,FordItem kind)
        {
            int total = (int)Invoke(village,"ItemCount",kind);
            foreach (var item in (IEnumerable)Field(village,"looseItems"))
                if ((FordItem)Field(item,"kind")==kind) total+=(int)Field(item,"count");
            return total;
        }

        static void CheckBridgeDrawing(FordVillage village, bool intact)
        {
            var bridge=(SpriteRenderer)Field(village,"bridgeArt");
            var camera=village.villageCamera.transform;
            var oldPosition=camera.position;
            try
            {
                // The map's ambient animations only run near the camera.
                var anchor=bridge.transform.position;
                camera.position=new Vector3(anchor.x,anchor.y,oldPosition.z);
                Invoke(village,"AnimateScenery",Time.time);
                var sprite=bridge.sprite;
                Assert((sprite.rect.y < sprite.texture.height*.5f)==intact,
                    "Ambient scenery changed the carpenter's bridge drawing");
            }
            finally { camera.position=oldPosition; }
        }
        static void CheckDoors(FordVillage v,Action<string> report)
        {
            byte[] path=(byte[])Field(v,"trail");
            int width=(int)Field(v,"trailWidth"), height=(int)Field(v,"trailHeight");
            int unit=(int)Field(Field(v,"wildMap"),"step");
            var gap=(Vector2)Field(v,"bridgePivot");
            bool Open(int x,int y) => x>=0 && y>=0 && x<width && y<height && path[y*width+x]!=0 &&
                !(Mathf.Abs(x*unit-gap.x)<21 && y*unit>=gap.y-47 && y*unit<=gap.y-6);
            var start=(Vector2)Field(v,"feet");
            int first=Mathf.RoundToInt(start.x/unit)+Mathf.RoundToInt(start.y/unit)*width;
            // A play-mode test may already have teleported the player away from the village start.
            var spawn=v.GetComponent<FordFlatVillage>();
            if (spawn) { var at=(Vector2)Field(spawn,"startAt"); first=Mathf.RoundToInt(at.x/unit)+Mathf.RoundToInt(at.y/unit)*width; }
            var seen=new bool[path.Length]; var visit=new Queue<int>(); visit.Enqueue(first); seen[first]=true;
            var neighbors=new[]{Vector2Int.left,Vector2Int.right,Vector2Int.up,Vector2Int.down};
            while (visit.Count>0)
            {
                int cur=visit.Dequeue();
                foreach(var d in neighbors)
                {
                    int x=cur%width+d.x,y=cur/width+d.y;
                    if (!Open(x,y)) continue;
                    int next=x+y*width;
                    if (seen[next]) continue;
                    seen[next]=true;
                    visit.Enqueue(next);
                }
            }
            int count=0;
            foreach (var site in (IEnumerable)Field(v,"worksites"))
            {
                var at=(Vector2)Field(site,"door");
                Assert((bool)Invoke(v,"CanStand",at) && seen[Mathf.RoundToInt(at.x/unit)+Mathf.RoundToInt(at.y/unit)*width],
                    "An occupied or unreachable workshop door: "+at);
                count++;
            }
            Assert(count>=6,"Missing workplaces");
            report(count+" doors reachable from the square while the north bridge is broken");
        }

        static void CheckMillSampling(FordVillage v,Action<string> report)
        {
            string[] fields={"millSeed","millTick","millGate","millHandle","grist"};
            var saved=Array.ConvertAll(fields,name=>Field(v,name));
            var input=new[] {0f,1f,0f,-1f,0f,1f};
            float smallestSwing=1;
            try
            {
                for(int seed=0;seed<12;seed++)
                {
                    float phase=1.73f+seed*23.691f;
                    var baseline=Vector2.zero;
                    foreach(int fps in new[]{30,60,144})
                    {
                        Set(v,"millSeed",phase); Set(v,"millTick",0); Set(v,"grist",0f);
                        Set(v,"millGate",.20f); Set(v,"millHandle",.20f-(float)Invoke(v,"MillSwayAt",0f));
                        float min=1,max=0;
                        for(int second=0;second<input.Length;second++)
                            for(int frame=1;frame<=fps;frame++)
                            {
                                Invoke(v,"AdvanceSluice",input[second],second+(float)frame/fps);
                                float gate=(float)Field(v,"millGate");
                                Assert(gate>=0 && gate<=1,"Mill gate exceeded its stops");
                                if (second==0) {min=Mathf.Min(min,gate); max=Mathf.Max(max,gate);}
                            }
                        var end=new Vector2((float)Field(v,"millGate"),(float)Field(v,"grist"));
                        if(fps==30) baseline=end;
                        else Assert(end.Equals(baseline),"Render frequency changed the sluice outcome");
                        smallestSwing=Mathf.Min(smallestSwing,max-min);
                    }
                }
                Assert(smallestSwing>.001f,"An unstirred gate did not respond to its stream");
                report("12 current seeds × 30/60/144 Hz: identical gate and grist for the same timed inputs; all stops respected");
            }
            finally {for(int j=0;j<fields.Length;j++) Set(v,fields[j],saved[j]);}
        }

        static IEnumerator PlayMill(FordVillage v,Keyboard keys,Action<string> report)
        {
            bool Open()=>Property<bool>(v,"CraftOpen");
            float Gate()=>(float)Field(v,"millGate");
            float Grist()=>(float)Field(v,"grist");
            void Steer()
            {
                float offset=Property<float>(v,"MillStream")-Gate();
                if(offset>.045f) Hold(keys,Key.D); else if(offset<-.045f) Hold(keys,Key.A); else Hold(keys);
            }
            CheckMillSampling(v,report);
            Hold(keys);
            float low=Gate(),high=Gate();
            for(int frame=0;frame<125;frame++)
            {
                yield return null; low=Mathf.Min(low,Gate()); high=Mathf.Max(high,Gate());
            }
            Assert(Open() && high-low>.035f,"Water pressure failed to sway an untouched gate");
            for(int frame=0;frame<270 && Grist()<.55f;frame++) { Steer(); yield return null; }
            Assert(Grist()>=.55f && Open(),"Could not build a partial mill order by following the band");
            Hold(keys,Key.D);
            for(int frame=0;frame<65 && Gate()<.985f;frame++) yield return null;
            Assert(!Property<bool>(v,"MillInBand") && Gate()>.98f,"Right stop was not outside the working band");
            float before=Grist();
            Assert(before>.20f,"Crossing the band edge erased too much grist");
            for(int f=0;f<20;f++) yield return null;
            float loss=before-Grist();
            Assert(loss>.09f && loss<.15f && Grist()>0,"Grist outside the band must fall gradually");
            for(int f=0;f<150 && Grist()>0;f++) yield return null;
            Assert(Grist()==0 && Open(),"Empty grist must stay at zero without completing the order");
            report($"Unattended drift {(high-low)*100:F1}% of travel; real D input left the band; lost {loss*100:F1}% in 0.8 seconds");
            for(int frame=0;frame<450 && Open();frame++) { Steer(); yield return null; }
            Hold(keys); yield return null;
            Assert(!Open(),"Could not recover from an empty mill order using A/D");
        }

        static IEnumerator Play(FordVillage v,Keyboard keys,Action<string> report)
        {
            int originalTrade=(int)Field(v,"profession");
            var originalFeet=(Vector2)Field(v,"feet");
            bool Open()=>Property<bool>(v,"CraftOpen");
            bool Mended()=>(bool)Field(v,"bridgeMended");
            int Stage()=>(int)Field(v,"stage");
            int[] Pattern()=>(int[])Field(v,"pattern");
            int[] Wanted()=>(int[])Field(v,"herbWanted");
            bool Signal()=> (bool)Invoke(v,"CraftBellSignal",new object[]{null,null});
            var names=new[] {"oil","bread","herbs","mill","bells","joinery"};
            var prizes=new[] {FordItem.Oil,FordItem.Bread,FordItem.Bandage,FordItem.Flour,FordItem.WispSalt,FordItem.Crossbow};
            CheckDoors(v,report);
            // Mill before the baker so the next bake consumes a public sack, independently of inventory capacity.
            var sequence=new[]{0,3,1,2,4,5};
            object stockedOven=null;
            int totalLights=((IList)Field(v,"burningTorches")).Count;
            int totalStarted=0;
            float previousDt=Time.captureDeltaTime;
            Time.captureDeltaTime=.04f;
            try
            {
                foreach (var role in sequence)
                {
                    int loops=0;
                    while((int)Field(v,"profession")!=role && loops++<7) yield return Tap(keys,Key.Tab);
                    Assert((int)Field(v,"profession")==role,"Cannot select "+names[role]);
                    var point=role==1 && stockedOven!=null ? (Vector2)Field(stockedOven,"door") : Property<Vector2>(v,"CraftWaypoint");
                    Stand(v,point);
                    yield return null;
                    var site=Field(v,"workTarget");
                    Assert((int)Field(site,"trade")==role && Property<bool>(v,"CraftNear"),"Cannot approach "+names[role]);
                    int before=(int)Field(site,"orders"), oldStock=Stock(v,prizes[role]);
                    yield return Tap(keys,Key.G);
                    Assert(Open(),"Station failed to open: "+names[role]);
                    yield return Tap(keys,Key.Escape);
                    Assert(!Open() && before==(int)Field(site,"orders") && oldStock==Stock(v,prizes[role]),"Cancel granted a resource");
                    yield return Tap(keys,Key.G);
                    Assert(Open(),"Cannot return to a cancelled station");
                    yield return Tap(keys,Key.H);
                    Assert((bool)Field(v,"workHelp"),"The job hint did not open");
                    float paused=(float)Field(v,"workAge");
                    yield return Tap(keys,Key.Space);
                    Assert((float)Field(v,"workAge")==paused && Open(),"Reading a hint advanced the minigame");
                    yield return Tap(keys,Key.H);
                    Assert(!(bool)Field(v,"workHelp"),"The job hint did not close");
                    var anchored=(Vector2)Field(v,"feet");
                    switch(role)
                    {
                        case 0:
                            yield return Tap(keys,Key.Space);
                            Assert(Stage()==0 && Field(v,"workHint")!=null,"Incorrect oil measure accepted");
                            for(int wick=0;wick<2;wick++)
                            {
                                Hold(keys,Key.Space);
                                for(int f=0; f<160 && (float)Field(v,"measure")<(float)Field(v,"oilMark");f++) yield return null;
                                Hold(keys); yield return null; yield return null;
                            }
                            if(totalLights<((IList)Field(v,"torches")).Count)
                                Assert(((IList)Field(v,"burningTorches")).Count==totalLights+1,"Dark watch fire stayed unlit");
                            break;
                        case 1:
                            for(int i=1;i<(int)Field(v,"cutLength");i++)
                            {
                                int delta=Pattern()[i]-Pattern()[i-1];
                                Key direction=delta switch { 3 => Key.S,-3=>Key.W,1=>Key.D,_=>Key.A };
                                yield return Tap(keys,direction);
                                if(i==1)
                                {
                                    yield return Tap(keys,Key.Backspace);
                                    Assert((int)Field(v,"cutCount")==1,"Cannot undo a scoring cut");
                                    yield return Tap(keys,direction);
                                }
                            }
                            Assert(stockedOven!=null && (int)Field(stockedOven,"flour")==0,"Baker failed to consume the public mill delivery");
                            break;
                        case 2:
                            for(int species=0;species<3;species++)
                            {
                                for(int i=0;i<Wanted()[species];i++) yield return Tap(keys,Key.Space);
                                if(species==0)
                                {
                                    yield return Tap(keys,Key.Space); yield return Tap(keys,Key.Backspace);
                                    Assert(((int[])Field(v,"herbIn"))[0]==Wanted()[0],"Cannot adjust an overfilled recipe");
                                }
                                if(species!=2) yield return Tap(keys,Key.D);
                            }
                            break;
                        case 3:
                            yield return PlayMill(v,keys,report);
                            foreach(var station in (IEnumerable)Field(v,"worksites"))
                                if ((int)Field(station,"flour")>0) stockedOven=station;
                            Assert(stockedOven!=null,"The mill failed to supply a bakery");
                            break;
                        case 4:
                            int len=(int)Field(v,"cutLength"); var bellKeys=new[]{Key.A,Key.S,Key.D};
                            IEnumerator Listen()
                            {
                                int f=0;
                                while ((float)Field(v,"workAge")-(float)Field(v,"replayFrom") <len*.58f+.27f && f++<450) yield return null;
                            }
                            yield return Listen(); yield return Tap(keys,bellKeys[(Pattern()[0]+1)%3]);
                            Assert(Stage()==0,"Wrong chime entered as a correct note");
                            yield return Listen();
                            for (int i=0;i<len;i++) yield return Tap(keys,bellKeys[Pattern()[i]]);
                            Assert(Signal(),"Successful peal failed to mark a rune/wounded resident");
                            Assert(Field(v,"chimes") is AudioSource,"Missing bell tones");
                            break;
                        case 5:
                            var gap=(Vector2)Field(v,"bridgePivot")+new Vector2(0,-28);
                            bool needed=!Mended();
                            CheckBridgeDrawing(v,Mended());
                            int cell=(int)Invoke(v,"Node",gap);
                            var mesh=(byte[])Field(v,"trail");
                            if(needed) Assert(!(bool)Invoke(v,"CanStand",gap) && mesh[cell]==0,"Broken bridge admits players or patrols in gap");
                            if(!(bool)Field(v,"timberBow")) yield return Tap(keys,Key.Q);
                            for(int joint=0;joint<2;joint++)
                            {
                                yield return Tap(keys,Key.Space);
                                Assert(Open() && Stage()==joint,"Wrong joint accepted");
                                for(int f=0; f<4 && (int)Field(v,"choice")!=Pattern()[joint];f++) yield return Tap(keys,Key.D);
                                yield return Tap(keys,Key.Space);
                            }
                            Assert(Mended() && (bool)Invoke(v,"CanStand",gap) && mesh[cell]!=0,"Repair did not restore the north crossing for both footprints and patrols");
                            CheckBridgeDrawing(v,true);
                            break;
                    }
                    Assert(!Open() && before+1==(int)Field(site,"orders"),"Work did not finish exactly once: "+names[role]);
                    Assert(oldStock<Stock(v,prizes[role]),"Reward absent from both satchel and ground: "+names[role]);
                    Assert(Vector2.Distance(anchored,(Vector2)Field(v,"feet"))<.05f,"A work input moved the traveller");
                    yield return Tap(keys,Key.G);
                    Assert(!Open() && (int)Field(site,"orders")==before+1,"Cooling station gave a duplicate reward");
                    report(names[role]+": cancel / keyboard minigame / world effect / reward / cooldown passed");
                    totalStarted++;
                }
                Assert(totalStarted==6,"Not all professions were exercised");
            }
            finally
            {
                Hold(keys); Time.captureDeltaTime=previousDt;
                Set(v,"profession",originalTrade); Stand(v,originalFeet);
            }
        }
    }
}
