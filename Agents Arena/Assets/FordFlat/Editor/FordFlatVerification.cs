using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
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
    public static class FordFlatVerification
    {
        const string Pending = "FordFlatVerification.Running";
        static readonly string[] Buildings = { "Bakehouse","Belfry","Carpentry","FerryHouse","Granary","HerbCottage","OilHouse","Shrine","Watermill" };
        static FordVillage village;
        static FordFlatVillage flat;
        static Keyboard keyboard;
        static IEnumerator steps;
        static string output;
        static int lastFrame;
        static readonly List<string> Tour = new(){ "frame\tyaw" };
        static readonly List<string> Data = new();
        static FordFlatVerification() => EditorApplication.update += Tick;

        public static void Run()
        {
            if (!Application.isBatchMode) throw new InvalidOperationException("Use a separate batch editor for verification.");
            EditorSceneManager.OpenScene(FordFlatBuild.Scene);
            SessionState.SetBool(Pending,true);
            EditorApplication.delayCall += EditorApplication.EnterPlaymode;
        }

        static void Tick()
        {
            if (!SessionState.GetBool(Pending,false) || !EditorApplication.isPlaying || Time.frameCount<=4 || lastFrame==Time.frameCount) return;
            lastFrame=Time.frameCount;
            try
            {
                if (steps == null)
                {
                    flat=Object.FindAnyObjectByType<FordFlatVillage>();
                    village=Object.FindAnyObjectByType<FordVillage>();
                    var args=Environment.GetCommandLineArgs();
                    int index=Array.IndexOf(args,"-fordFlatProof");
                    output=Path.GetFullPath(index<0 ? "../build/ford-flat/proof" : args[index+1]);
                    Directory.CreateDirectory(Path.Combine(output,"tour"));
                    steps=Exercise();
                }
                if(steps.MoveNext()) return;
                File.WriteAllLines(Path.Combine(output,"checks.txt"),Data);
                Debug.Log("FORD_FLAT_VERIFIED " + string.Join(" | ",Data));
                Finish(0);
            }
            catch(Exception e) { Debug.LogException(e); Finish(1); }
        }

        static void Finish(int result)
        {
            SessionState.SetBool(Pending,false);
            if(keyboard!=null) InputSystem.RemoveDevice(keyboard);
            EditorApplication.Exit(result);
        }

        static void Require(bool value,string message)
        {
            if(!value) throw new InvalidDataException(message);
        }

        static void Press(params Key[] down) => InputSystem.QueueStateEvent(keyboard,new KeyboardState(down));
        static FieldInfo Field(string name) => typeof(FordVillage).GetField(name,BindingFlags.NonPublic|BindingFlags.Instance);
        static Vector2 Feet => (Vector2)Field("feet").GetValue(village);

        static void Stand(Vector2 feet)
        {
            foreach(var name in new[]{"feet","previousFeet","cameraFocus"}) Field(name).SetValue(village,feet);
            foreach(var name in new[]{"cameraVelocity","lead","leadVelocity"}) Field(name).SetValue(village,Vector2.zero);
        }

        static Texture2D Capture(string name=null)
        {
            var camera=village.villageCamera;
            var prior=camera.targetTexture;
            var active=RenderTexture.active;
            var target=RenderTexture.GetTemporary(960,540,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.sRGB);
            try
            {
                camera.targetTexture=target;
                camera.Render();
                RenderTexture.active=target;
                var photo=new Texture2D(target.width,target.height,TextureFormat.RGB24,false);
                photo.ReadPixels(new Rect(0,0,photo.width,photo.height),0,0);
                photo.Apply();
                if(name!=null) File.WriteAllBytes(Path.Combine(output,name+".png"),photo.EncodeToPNG());
                return photo;
            }
            finally { camera.targetTexture=prior; RenderTexture.active=active; RenderTexture.ReleaseTemporary(target); }
        }

        static void Photo(string name) => Object.DestroyImmediate(Capture(name));
        static int Difference(Texture2D a,Texture2D b)
        {
            var left=a.GetPixels32();var right=b.GetPixels32();
            return left.Where((c,i)=>Math.Abs(c.r-right[i].r)+Math.Abs(c.g-right[i].g)+Math.Abs(c.b-right[i].b)>12).Count();
        }

        static void CompareGlass(string title)
        {
            var window=Object.FindObjectsByType<SpriteRenderer>(FindObjectsSortMode.None)
                .Where(r=>r.name=="Bakehouse").Select(r=>r.sharedMaterial).First();
            var glass=window.GetTexture("_FordCelGlass");
            Require(window.GetFloat("_FordUseCelGlass")>.5f && glass,"The bakery has no drawn glass");
            var transparent=new Texture2D(1,1);transparent.SetPixel(0,0,Color.clear);transparent.Apply();
            var a=Capture();
            try
            {
                window.SetTexture("_FordCelGlass",transparent);
                var b=Capture();
                int diff=Difference(a,b);
                Data.Add(title+": "+diff+" pixels respond to the painted bakery window mask");
                Object.DestroyImmediate(b);
                Require(diff>6,"The window shader has no visible effect at "+title);
            }
            finally { window.SetTexture("_FordCelGlass",glass);Object.DestroyImmediate(a);Object.DestroyImmediate(transparent); }
        }

        static void CompareTurnGlass(SpriteRenderer bakery)
        {
            var original=new MaterialPropertyBlock();
            bakery.GetPropertyBlock(original);
            var empty=new MaterialPropertyBlock();
            bakery.GetPropertyBlock(empty);
            empty.SetVector("_FordCelSources",Vector4.zero);
            var before=Capture("bakery-night-turn");
            try
            {
                bakery.SetPropertyBlock(empty);
                var after=Capture();
                int changed=Difference(before,after);
                Object.DestroyImmediate(after);
                Require(changed>6,"The intermediate drawing lost its window illumination.");
                Data.Add(changed+" window pixels responded during the turn at "+flat.CameraAngle.ToString("F1")+" degrees");
            }
            finally { bakery.SetPropertyBlock(original);Object.DestroyImmediate(before); }
        }

        static IEnumerator WalkInWeather()
        {
            var start=new Vector2(941,644);
            Field("timeOfDay").SetValue(village,.97f);
            Field("nightSelected").SetValue(village,true);
            Field("airSeed").SetValue(village,30f);
            var weather=Field("nightWeather");
            string[] modes={"rain","fog","blizzard","storm"};
            for(int mode=0;mode<modes.Length;mode++)
            {
                string folder="weather/"+modes[mode];
                Directory.CreateDirectory(Path.Combine(output,folder));
                weather.SetValue(village,Enum.ToObject(weather.FieldType,mode));
                var weight=Vector4.zero;weight[mode]=1;
                Field("weatherWeights").SetValue(village,weight);
                Field("nextStrike").SetValue(village,Time.timeSinceLevelLoad+120);
                Stand(start);yield return null;
                Press(Key.D);
                for(int frame=0;frame<18;frame++)
                {
                    if(frame==2) Press(Key.D,(mode&1)==0 ? Key.E : Key.Q);
                    if(frame==4) Press(Key.D);
                    if(mode==3 && frame==9)
                    {
                        Field("strikeGround").SetValue(village,Feet+new Vector2(24,-25));
                        Field("strikeAt").SetValue(village,Time.timeSinceLevelLoad);
                        Field("strikeSeed").SetValue(village,19f);
                    }
                    yield return null;
                    Photo(folder+"/"+frame.ToString("D2"));
                }
                Press();yield return null;
                Require(Vector2.Distance(start,Feet)>27,"Walking was obstructed during "+modes[mode]);
                Data.Add(modes[mode]+": walked "+Vector2.Distance(start,Feet).ToString("F1")+" native pixels while turning");
            }
        }

        // Record the two reported locations through ordinary camera and walking input.
        static IEnumerator FilmMillAndWell(FordVillage.Layout map)
        {
            const int frames=132;
            Time.captureDeltaTime=1f/60;
            var mill=map.objects.Single(p=>p.asset=="Watermill");
            var well=map.objects.Where(p=>p.asset=="Well").OrderBy(p=>Vector2.Distance(new Vector2(p.x,p.y),new Vector2(566,693))).First();
            var canStand=typeof(FordVillage).GetMethod("CanStand",BindingFlags.NonPublic|BindingFlags.Instance);
            bool Open(Vector2 p)=>(bool)canStand.Invoke(village,new object[]{p});
            string folder=Path.Combine(output,"walkthrough");
            Directory.CreateDirectory(folder);
            int shot=0;
            foreach(var location in new[]{(mill,6),(well,7)})
            {
                var centre=new Vector2(location.Item1.x,location.Item1.y);
                int bearing=location.Item2;
                flat.RequestTurn(bearing-flat.CurrentBearing);
                Field("timeOfDay").SetValue(village,.5f);
                Field("weatherWeights").SetValue(village,Vector4.zero);
                var start=centre+new Vector2(0,31);
                if(!Open(start))
                {
                    start=Enumerable.Range(-45,91).SelectMany(x=>Enumerable.Range(10,51)
                        .Select(y=>centre+new Vector2(x,y))).Where(Open).OrderBy(p=>(p-start).sqrMagnitude).First();
                }
                Stand(start);Press();
                for(int t=0;t<32;t++) yield return null;
                Vector2 before=Feet;
                Vector2 backTo=before;
                for(int t=0;t<frames;t++)
                {
                    if(t==8 || t==86) Press(t==8 ? Key.E : Key.Q);
                    if(t==10 || t==88 || t==65) Press();
                    if(t==45)
                    {
                        // Pick an open stroke along the real passage map in this orientation.
                        var candidates=new[]{(Key.D,Vector2.right),(Key.A,Vector2.left),(Key.W,Vector2.down),(Key.S,Vector2.up)};
                        float rad=-flat.CameraAngle*Mathf.Deg2Rad,c=Mathf.Cos(rad),sn=Mathf.Sin(rad);
                        Vector2 Ground(Vector2 d)=>new(c*d.x-sn*d.y,sn*d.x+c*d.y);
                        var pick=candidates.Where(k=>Enumerable.Range(1,23).All(j=>Open(Feet+Ground(k.Item2)*j)))
                            .OrderBy(k=>(Feet+Ground(k.Item2)*22-centre).sqrMagnitude).ToArray();
                        Require(pick.Length>0,"No traversable approach at "+location.Item1.asset);
                        Press(pick[0].Item1);
                    }
                    yield return null;
                    Photo("walkthrough/"+(shot++).ToString("D3"));
                    if(t==65) backTo=Feet;
                }
                Require(Vector2.Distance(before,backTo)>12,"Walkthrough did not move at "+location.Item1.asset);
                Data.Add(location.Item1.asset+": filmed walking "+Vector2.Distance(before,backTo).ToString("F1")+" native pixels and two turns");
            }
        }

        static IEnumerator Exercise()
        {
            Require(flat && village && village.villageCamera.orthographic,"Missing orthographic flat scene");
            Application.runInBackground=true;Time.captureDeltaTime=1f/30;
            InputSystem.settings=Object.Instantiate(InputSystem.settings);
            InputSystem.settings.editorInputBehaviorInPlayMode=InputSettings.EditorInputBehaviorInPlayMode.AllDeviceInputAlwaysGoesToGameView;
            InputSystem.settings.backgroundBehavior=InputSettings.BackgroundBehavior.IgnoreFocus;
            keyboard=InputSystem.AddDevice<Keyboard>();keyboard.MakeCurrent();
            for(int i=0;i<4;i++) yield return null;
            Require(flat.DrawingCount==23,"Expected nine houses and fourteen prop drawings");
            var renderers=Object.FindObjectsByType<SpriteRenderer>(FindObjectsSortMode.None);
            var houses=renderers.Where(r=>Buildings.Contains(r.name)).ToArray();
            var map=JsonUtility.FromJson<FordVillage.Layout>(village.layout.text);
            Require(houses.Length==map.objects.Count(p=>Buildings.Contains(p.asset)),"Missing house placement");
            Require(!Object.FindObjectsByType<MeshRenderer>(FindObjectsSortMode.None).Any(r=>r.enabled),"Visible 3D mesh in 2D village");
            var bakery=houses.OrderBy(r=>Vector3.Distance(r.transform.position,village.villageCamera.transform.position)).First(r=>r.name=="Bakehouse");
            var originalPositions=houses.ToDictionary(r=>r,r=>(Vector2)r.transform.position);
            var ground=village.paths.imageContentsHash;
            Data.Add(houses.Length+" original house placements; orthographic XY camera; zero visible MeshRenderers");
            var arrival=Capture("arrival");
            int errors=arrival.GetPixels32().Count(p=>p.r>205 && p.g<45 && p.b>205);
            Object.DestroyImmediate(arrival);
            Require(errors<20,"GPU shader error pixels in arrival capture: "+errors);
            Photo("tour/000");
            Tour.Add("0\t0.000");
            for(int k=0;k<8;k++)
            {
                Require(flat.CurrentBearing==k,$"Incorrect bearing at {k}");
                Require(Mathf.Abs(Mathf.DeltaAngle(flat.CameraAngle,k*45))<.05f,"Camera did not settle");
                foreach(var r in houses)
                {
                    var b=(r.flipX ? -k : k)&7;
                    Require(flat.TryGetFrame(r.name,b,out var reference),"Missing view "+r.name);
                    Require(r.enabled && r.sprite && r.sprite.texture==reference.texture && r.sprite.rect.x==reference.rect.x &&
                        Mathf.RoundToInt((r.sprite.rect.y-reference.rect.y)/reference.rect.height)%2==0,"Wrong directional frame "+r.name);
                    Require(Vector2.Distance(originalPositions[r],r.transform.position)<.0001f,r.name+" moved on map");
                }
                Photo("street-"+k);
                FordFlatDrawingReview.Capture(village,flat,Path.Combine(output,"objects"),k*16);
                Press(Key.E);
                for(int f=0;f<14;f++)
                {
                    yield return null;if(f==1)Press();
                    if(k>0 && (f==4 || f==6)) FordFlatDrawingReview.Capture(village,flat,Path.Combine(output,"turn"),k*16+f);
                    if(k==0 && f>=1 && f<=8) FordFlatDrawingReview.Capture(village,flat,Path.Combine(output,"turn"),f);
                    var idx=Tour.Count-1; Photo("tour/"+idx.ToString("D3"));
                    Tour.Add(idx+"\t"+flat.CameraAngle.ToString("F3",System.Globalization.CultureInfo.InvariantCulture));
                }
            }
            // The tour includes an exposure at the starting orientation.
            File.WriteAllLines(Path.Combine(output,"tour","frames.tsv"),Tour);
            Require(flat.CurrentBearing==0 && village.paths.imageContentsHash==ground,"Passage or bearing changed after a full turn");
            Press(Key.Q);yield return null;Press();
            for(int i=0;i<14;i++) yield return null;
            Require(flat.CurrentBearing==7,"Q did not reverse the orbit");
            Press(Key.E);yield return null;Press();for(int i=0;i<14;i++) yield return null;
            // Reverse a turn while the scene is moving, then continue in the same direction.
            Press(Key.E);yield return null;Press();for(int i=0;i<3;i++)yield return null;
            float partial=flat.CameraAngle;
            Require(partial>0 && partial<45,"Missing intermediate camera heading");
            Press(Key.Q);yield return null;Press();for(int i=0;i<14;i++)yield return null;
            Require(flat.CurrentBearing==0 && Mathf.Abs(Mathf.DeltaAngle(flat.CameraAngle,0))<.05f,"Mid-turn reversal failed");
            var start=Feet; Press(Key.D); for(int i=0;i<8;i++)yield return null;Press();yield return null;
            Require(Feet.x>start.x+3,"Player did not walk on original passage map");
            Stand(start);for(int i=0;i<3;i++)yield return null;
            Data.Add("Q/E full rotation, walking, fixed world anchors and unchanged passage verified");
            // Sample one original facade at a consistent viewing distance across day, dusk and night.
            Vector2 doorstep=(Vector2)bakery.transform.position;
            Stand(new Vector2(doorstep.x*32,-doorstep.y*32+26));
            foreach(var sample in new[]{("day",.5f),("dusk",.755f),("night",.94f)})
            {
                Field("timeOfDay").SetValue(village,sample.Item2);
                for(int f=0;f<3;f++) yield return null;
                Photo("bakery-"+sample.Item1);
                CompareGlass(sample.Item1);
            }
            Press(Key.E);yield return null;Press();
            for(int f=0;f<14;f++)
            {
                yield return null;
                if(f==4) CompareTurnGlass(bakery);
            }
            Photo("bakery-night-45");CompareGlass("night-45");
            // Use the regular F interaction at the oil torch, then compare in one animation frame.
            var torch=map.objects.First(p=>p.asset=="OilTorch" && p.x==965);
            Stand(new Vector2(torch.x+5,torch.y+12));
            for(int f=0;f<4;f++)yield return null;
            var before=(System.Collections.IList)Field("burningTorches").GetValue(village);
            int burning=before.Count;
            var live=typeof(FordVillage).GetMethod("UpdateDaylight",BindingFlags.Instance|BindingFlags.NonPublic);
            Press(Key.F);yield return null;yield return null;Press();yield return null;
            Require(Math.Abs(burning-before.Count)==1,"Regular F failed to change burning torches");
            float t=Time.timeSinceLevelLoad;
            var off=Capture("torch-a");
            live.Invoke(village,new object[]{0f,t,false,true});
            var on=Capture("torch-b");
            int changed=Difference(off,on);Object.DestroyImmediate(off);Object.DestroyImmediate(on);
            Require(changed>40,"F changed state but torch illumination was invisible");
            Data.Add(changed+" pixels changed in a fixed-frame torch comparison");
            var mill=map.objects.First(p=>p.asset=="Watermill");
            Stand(new Vector2(mill.x,mill.y+28));
            var watermill=houses.First(r=>r.name=="Watermill");
            var poses=new HashSet<Sprite>();
            for(int f=0;f<55;f++){yield return null;poses.Add(watermill.sprite);}
            Require(poses.Count>=7,"Watermill motion froze or lost frames");
            Photo("mill-45");Data.Add(poses.Count+" distinct painted wheel phases during live play");
            FordFlatWeatherVerification.Check(village,output);
            var weatherWalk=WalkInWeather();while(weatherWalk.MoveNext()) yield return weatherWalk.Current;
            if(Array.IndexOf(Environment.GetCommandLineArgs(),"-fordFlatCloseWalk")>=0)
            {
                var film=FilmMillAndWell(map);
                while(film.MoveNext()) yield return film.Current;
            }
            Data.Add("23 placed object types photographed at eight bearings and during the first turn; four weathers checked across movement and rotation");
        }
    }
}
