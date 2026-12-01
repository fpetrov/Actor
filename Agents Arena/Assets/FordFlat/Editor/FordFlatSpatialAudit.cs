using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using Object=UnityEngine.Object;

namespace Actor.Presentation.FordFlat.Editor
{
    // Capture the production camera and materials. The independent depth oracle
    // compares each fully composed pixel with real GPU renders of non-overlapping groups.
    [InitializeOnLoad]
    public static class FordFlatSpatialAudit
    {
        const string Pending="FordFlatSpatialAudit.Running";
        const int MapFrame=2504, Ppu=32, TestLayer=30;
        static FordVillage village;
        static FordFlatVillage flat;
        static Camera camera;
        static Keyboard keyboard;
        static IEnumerator run;
        static int last;
        static string output;
        static SpriteRenderer[] subjects, directionals;
        static readonly Dictionary<SpriteRenderer,(Vector2 root,float bias)> billboards=new();
        static SpriteRenderer traveller;
        static readonly Dictionary<SpriteRenderer,int> rails=new();
        static readonly List<string> walks=new(){"site\tdegrees\tfeetX\tfeetY\tmapX\tmapY"};
        static readonly CultureInfo C=CultureInfo.InvariantCulture;
        static readonly BindingFlags Private=BindingFlags.Instance|BindingFlags.NonPublic;

        static FordFlatSpatialAudit() => EditorApplication.update+=Tick;
        public static void Run()
        {
            if(!Application.isBatchMode) throw new InvalidOperationException("Run in an isolated editor.");
            EditorSceneManager.OpenScene(FordFlatBuild.Scene);
            SessionState.SetBool(Pending,true);
            EditorApplication.delayCall+=EditorApplication.EnterPlaymode;
        }
        static void Tick()
        {
            if(!SessionState.GetBool(Pending,false)||!EditorApplication.isPlaying||Time.frameCount<6||last==Time.frameCount) return;
            last=Time.frameCount;
            try
            {
                if(run==null)
                {
                    village=Object.FindAnyObjectByType<FordVillage>(); flat=Object.FindAnyObjectByType<FordFlatVillage>();
                    camera=village.villageCamera;
                    output=Environment.GetEnvironmentVariable("FORD_SPATIAL_PROOF");
                    if(string.IsNullOrWhiteSpace(output)) throw new ArgumentException("Set FORD_SPATIAL_PROOF.");
                    Directory.CreateDirectory(output);
                    directionals=Object.FindObjectsByType<SpriteRenderer>(FindObjectsSortMode.None)
                        .Where(r=>flat.TryGetFrame(r.name,0,out _) && r.enabled)
                        .OrderBy(r=>r.name,StringComparer.Ordinal).ThenBy(r=>r.transform.position.x).ThenBy(r=>r.transform.position.y).ToArray();
                    var standing=(IEnumerable)typeof(FordVillage).GetField("standingScenery",Private).GetValue(village);
                    foreach(var registration in standing)
                    {
                        var type=registration.GetType();
                        var renderer=(SpriteRenderer)type.GetField("ink").GetValue(registration);
                        if(renderer && renderer.enabled)
                            billboards[renderer]=((Vector2)type.GetField("root").GetValue(registration),(float)type.GetField("bias").GetValue(registration));
                    }
                    traveller=(SpriteRenderer)typeof(FordVillage).GetField("player",Private).GetValue(village);
                    billboards[traveller]=(Feet,0);
                    foreach(var r in Object.FindObjectsByType<SpriteRenderer>(FindObjectsSortMode.None))
                        if(r.enabled && (r.name.EndsWith(" north rail",StringComparison.Ordinal) || r.name.EndsWith(" south rail",StringComparison.Ordinal)))
                            rails[r]=r.name.Contains("north") ? 1 : 2;
                    subjects=directionals.Concat(rails.Keys).Concat(billboards.Keys).Distinct().ToArray();
                    if(directionals.Length<100)throw new InvalidDataException("Directional drawings failed to load");
                    InputSystem.settings=Object.Instantiate(InputSystem.settings);
                    InputSystem.settings.editorInputBehaviorInPlayMode=InputSettings.EditorInputBehaviorInPlayMode.AllDeviceInputAlwaysGoesToGameView;
                    InputSystem.settings.backgroundBehavior=InputSettings.BackgroundBehavior.IgnoreFocus;
                    keyboard=InputSystem.AddDevice<Keyboard>(); keyboard.MakeCurrent();
                    Application.runInBackground=true;
                    Time.captureDeltaTime=.39f/16;
                    run=Environment.GetEnvironmentVariable("FORD_SPATIAL_INSPECT_ONLY")=="1" ? CheckFormerIntersections() : Exercise();
                }
                if(run.MoveNext()) return;
                if(walks.Count>1)File.WriteAllLines(Path.Combine(output,"walk.tsv"),walks);
                Debug.Log("FORD_SPATIAL_DONE "+directionals.Length+" directional, "+billboards.Count+" billboard placements; "+(walks.Count-1)+" route exposures");
                SessionState.SetBool(Pending,false);EditorApplication.Exit(0);
            }
            catch(Exception e){Debug.LogException(e);SessionState.SetBool(Pending,false);EditorApplication.Exit(1);}
        }

        static void Set(string name,object value) => typeof(FordVillage).GetField(name,Private).SetValue(village,value);
        static Vector2 Feet => (Vector2)typeof(FordVillage).GetField("feet",Private).GetValue(village);
        static void Stand(Vector2 feet)
        {
            foreach(var name in new[]{"feet","previousFeet","cameraFocus"}) Set(name,feet);
            foreach(var name in new[]{"cameraVelocity","lead","leadVelocity"}) Set(name,Vector2.zero);
        }
        static void Press(params Key[] keys)=>InputSystem.QueueStateEvent(keyboard,new KeyboardState(keys));
        static void SaveFrame(string name, int width,int height)
        {
            var destination=Path.Combine(output,name+".png");Directory.CreateDirectory(Path.GetDirectoryName(destination));
            var target=RenderTexture.GetTemporary(width,height,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.sRGB);
            var previous=camera.targetTexture;var active=RenderTexture.active;
            var photo=new Texture2D(width,height,TextureFormat.RGB24,false);
            try
            {
                camera.targetTexture=target;camera.Render();RenderTexture.active=target;
                photo.ReadPixels(new Rect(0,0,width,height),0,0,false);photo.Apply();
                File.WriteAllBytes(destination,photo.EncodeToPNG());
            }
            finally
            {
                camera.targetTexture=previous;RenderTexture.active=active;RenderTexture.ReleaseTemporary(target);Object.DestroyImmediate(photo);
            }
        }
        static string F(float value)=>value.ToString("R",C);
        static Vector2 Anchor(SpriteRenderer r)
            => new(r.transform.position.x*Ppu,-r.transform.position.y*Ppu);

        static void MapPose(int exposure)
        {
            string dir="map/"+exposure.ToString("D2")+"/";
            var groups=new List<List<Rect>>();var members=new List<int>();
            var pieces=subjects.Select(r=>r.GetComponentsInChildren<SpriteRenderer>(true)
                .Where(p=>p==r || p.name=="Paint edge").ToArray()).ToArray();
            var layers=pieces.Select(group=>group.Select(r=>r.gameObject.layer).ToArray()).ToArray();
            void Include(int index,bool enabled)
            {
                for(int j=0;j<pieces[index].Length;j++)
                    pieces[index][j].gameObject.layer=enabled ? TestLayer : layers[index][j];
            }
            var records=new List<string>{"id\tasset\tx\ty\tflip\tphase\tkey\tgroup\tyaw\ttick\tcard\tleft\ttop\twidth\theight\tdepth\tpart"};
            var pos=camera.transform.position;var size=camera.orthographicSize;var aspect=camera.aspect;var mask=camera.cullingMask;
            var clear=camera.clearFlags;var bg=camera.backgroundColor;
            try
            {
                camera.transform.position=new Vector3(1024f/Ppu,-704f/Ppu,pos.z);
                camera.orthographicSize=MapFrame/(2f*Ppu);camera.aspect=1;
                camera.clearFlags=CameraClearFlags.SolidColor;camera.backgroundColor=new Color(.07f,.13f,.11f);
                camera.cullingMask=1<<TestLayer;
                for(int i=0;i<subjects.Length;i++)Include(i,true);
                SaveFrame(dir+"composite",MapFrame,MapFrame);
                int tick=Mathf.RoundToInt(flat.CameraAngle*128/360)&127;
                for(int i=0;i<subjects.Length;i++)
                {
                    var r=subjects[i];var ink=r.sprite;var feet=Anchor(r);
                    var c=camera.transform.InverseTransformPoint(r.transform.position)*Ppu;
                    var w=ink.rect.width;var h=ink.rect.height;
                    var pivot=ink.pivot;
                    bool card=billboards.TryGetValue(r,out var post);
                    int pad=card ? 7 : 20;
                    var rect=new Rect(c.x-(r.flipX ? w-pivot.x : pivot.x)-pad,c.y-pivot.y-pad,w+2*pad,h+2*pad);
                    int g=groups.FindIndex(group=>group.All(s=>!s.Overlaps(rect)));
                    if(g<0){g=groups.Count;groups.Add(new List<Rect>());}
                    groups[g].Add(rect);members.Add(g);
                    int row=Mathf.RoundToInt((ink.texture.height-ink.rect.yMax)/h);
                    int key=(row%2)*4+Mathf.RoundToInt(ink.rect.xMin/w);
                    var root=r==traveller ? Feet : post.root;
                    float radians=flat.CameraAngle*Mathf.Deg2Rad;
                    float depth=Mathf.Round(Mathf.Sin(radians)*root.x+Mathf.Cos(radians)*root.y+post.bias);
                    rails.TryGetValue(r,out var part);
                    string asset=part==0 ? r.name : r.name.Split(' ')[0];
                    if(part==0 && asset is "Footbridge" or "RepairBridge")part=-1;
                    records.Add(string.Join("\t",i,asset,F(feet.x),F(feet.y),r.flipX?1:0,row/2,key,g,F(flat.CameraAngle),tick,card?1:0,
                        Mathf.FloorToInt(MapFrame*.5f+rect.xMin),Mathf.FloorToInt(MapFrame*.5f-rect.yMax),
                        Mathf.CeilToInt(rect.width)+1,Mathf.CeilToInt(rect.height)+1,F(depth),part));
                }
                for(int g=0;g<groups.Count;g++)
                {
                    for(int i=0;i<subjects.Length;i++)Include(i,members[i]==g);
                    SaveFrame(dir+"group-"+g.ToString("D2"),MapFrame,MapFrame);
                }
                File.WriteAllLines(Path.Combine(output,dir,"subjects.tsv"),records);
            }
            finally
            {
                for(int i=0;i<subjects.Length;i++)Include(i,false);
                camera.transform.position=pos;camera.orthographicSize=size;camera.aspect=aspect;camera.cullingMask=mask;camera.clearFlags=clear;camera.backgroundColor=bg;
            }
        }

        static Vector2 NearestWalkable(Vector2 p)
        {
            var canStand=typeof(FordVillage).GetMethod("CanStand",Private);
            for(int radius=0;radius<160;radius+=3)
                for(int i=0;i<24;i++)
                {
                    float angle=i*Mathf.PI/12;
                    var q=p+radius*new Vector2(Mathf.Cos(angle),Mathf.Sin(angle));
                    if((bool)canStand.Invoke(village,new object[]{q})) return q;
                }
            throw new InvalidDataException("No accessible ground near "+p);
        }
        static Key ChooseWalk(Vector2 destination,float yaw)
        {
            Vector2 feet=Feet;
            var method=typeof(FordVillage).GetMethod("CanStand",Private);
            Key[] keys={Key.D,Key.S,Key.A,Key.W};
            int best=0;float score=float.NegativeInfinity;
            for(int i=0;i<4;i++)
            {
                float a=(i*90-yaw)*Mathf.Deg2Rad;
                var delta=new Vector2(Mathf.Cos(a),Mathf.Sin(a));
                float distance=0;
                for(int j=2;j<25;j+=2)
                {
                    if(!(bool)method.Invoke(village,new object[]{feet+delta*j}))break;
                    distance=j;
                }
                float rank=distance-Vector2.Distance(feet+delta*distance,destination)*.65f;
                if(rank>score){score=rank;best=i;}
            }
            return keys[best];
        }
        [Serializable] private sealed class Tour { public Checkpoint[] views; public Target[] targets; }
        [Serializable] private sealed class Checkpoint { public int x,y; public int[] targets; }
        [Serializable] private sealed class Target { public int i,j,x,y; public string phase; }

        static IEnumerator CheckFormerIntersections()
        {
            var source=Environment.GetEnvironmentVariable("FORD_SPATIAL_TOUR");
            if(string.IsNullOrEmpty(source))yield break;
            var tour=JsonUtility.FromJson<Tour>(File.ReadAllText(source));
            camera.aspect=16f/9;
            var hits=new int[tour.targets.Length];
            var slant=new bool[tour.targets.Length];
            bool Visible(Target t)
            {
                var pos=camera.transform.InverseTransformPoint(new Vector3(t.x/(float)Ppu,-t.y/(float)Ppu,0));
                return Mathf.Abs(pos.x)<camera.orthographicSize*camera.aspect && Mathf.Abs(pos.y)<camera.orthographicSize;
            }
            var report=new List<string>{"checkpoint\tdegrees\tfeetX\tfeetY\tseen"};
            for(int i=0;i<tour.views.Length;i++)
            {
                var visit=tour.views[i];
                var point=new Vector2(visit.x,visit.y);
                Stand(NearestWalkable(point));Press();
                Set("timeOfDay",.52f);
                for(int frame=0;frame<3;frame++)yield return null;
                void Expose(int index)
                {
                    SaveFrame("inspection/"+i.ToString("D3")+"-"+index,640,360);
                    int seen=0;
                    for(int id=0;id<tour.targets.Length;id++)
                    {
                        var t=tour.targets[id];
                        if(Visible(t))
                        {
                            if(Array.IndexOf(visit.targets,id)>=0)seen++;hits[id]++;
                            if(Mathf.Abs(Mathf.DeltaAngle(Mathf.Round(flat.CameraAngle/90)*90,flat.CameraAngle))>.2f)slant[id]=true;
                        }
                    }
                    report.Add(string.Join("\t",i,F(flat.CameraAngle),F(Feet.x),F(Feet.y),seen));
                }
                var enter=flat.CameraAngle;
                Key turn=(i%2==0) ? Key.E : Key.Q;
                var walk=ChooseWalk(point+Vector2.right*8,enter);
                Expose(0);Press(walk,turn);yield return null;Press(walk);
                for(int f=0;Mathf.Abs(Mathf.DeltaAngle(enter,flat.CameraAngle))<19;f++)
                {
                    if(f>40)throw new InvalidDataException("Turn stalled during inspection");
                    yield return null;
                }
                Expose(1);Press();yield return null;
                for(int f=0;f<15;f++)yield return null;
                Expose(2);
            }
            // A diagonal camera cannot see both outer corners of a rectangular map
            // while keeping the frame on land. Walk to any such corner and photograph
            // the first few degrees of the real turn before the corner leaves view.
            int extra=0;
            for(int id=0;id<hits.Length;id++)
            {
                if(hits[id]>=2 && slant[id])continue;
                var t=tour.targets[id];Stand(NearestWalkable(new Vector2(t.x,t.y)));
                flat.RequestTurn(-flat.CurrentBearing);
                Press();for(int f=0;f<24;f++)yield return null;
                Press(Key.E);yield return null;Press();
                for(int f=0;f<16;f++)
                {
                    if(Visible(t) && flat.CameraAngle>.2f && flat.CameraAngle<44.5f)
                    {
                        SaveFrame("boundaries/"+extra.ToString("D2")+"-"+f.ToString("D2"),640,360);
                        for(int j=0;j<hits.Length;j++)if(Visible(tour.targets[j])){hits[j]++;slant[j]=true;}
                        report.Add(string.Join("\t","edge-"+extra,F(flat.CameraAngle),F(Feet.x),F(Feet.y),1));
                        if(hits[id]>=2)break;
                    }
                    yield return null;
                }
                for(int f=0;f<20;f++)yield return null;
                extra++;
            }
            File.WriteAllLines(Path.Combine(output,"inspection.tsv"),report);
            File.WriteAllLines(Path.Combine(output,"target-visibility.tsv"),tour.targets.Select((target,i)=>
                string.Join("\t",i,target.x,target.y,hits[i],slant[i]?1:0)));
            if(hits.Any(n=>n<2) || slant.Any(value=>!value))throw new InvalidDataException("Game camera failed to cover "+hits.Count(n=>n<2)+" reported conflict centres in two exposures.");
            Debug.Log("FORD_SPATIAL_INSPECTED "+tour.views.Length+" play locations; "+hits.Length+" old and corrected collision centres in at least two real camera exposures");
        }

        static IEnumerator Exercise()
        {
            camera.aspect=4f/3;
            Set("timeOfDay",.52f);
            for(int i=0;i<4;i++)yield return null;
            for(int k=0;k<8;k++)
            {
                MapPose(3*k);
                Press(Key.E);yield return null;Press();
                for(int n=0;Mathf.DeltaAngle(k*45,flat.CameraAngle)<8;n++){if(n>50)throw new InvalidDataException("Map orbit failed to start");yield return null;}
                MapPose(3*k+1);
                for(int n=0;Mathf.DeltaAngle(k*45,flat.CameraAngle)<20;n++){if(n>50)throw new InvalidDataException("Map orbit failed to start");yield return null;}
                MapPose(3*k+2);
                while(Mathf.Abs(Mathf.DeltaAngle((k+1)*45,flat.CameraAngle))>.1f)yield return null;
                for(int f=0;f<2;f++)yield return null;
            }
            var wells=directionals.Where(r=>r.name=="Well").ToList();
            var names=new[]{"Watermill","Belfry","HerbCottage","Carpentry","FerryHouse","Footbridge","RepairBridge","Granary","OilHouse","Bakehouse","Shrine"};
            wells.AddRange(names.Select(name=>directionals.First(r=>r.name==name)));
            foreach(var r in wells)
            {
                var anchor=Anchor(r);
                string site=r.name+"-"+(r.name=="Well" ? wells.IndexOf(r).ToString() : "route");
                Stand(NearestWalkable(anchor+new Vector2(0,19)));Press();
                Set("timeOfDay",.52f);
                for(int f=0;f<3;f++) yield return null;
                float distance=0;
                for(int k=0;k<8;k++)
                {
                    float rad=(k*45+45)*Mathf.Deg2Rad;
                    Vector2 goal=anchor+30*new Vector2(Mathf.Cos(rad),Mathf.Sin(rad));
                    Key walk=ChooseWalk(goal,k*45);
                    void Photo(int idx)
                    {
                        SaveFrame("walk/"+site+"/"+idx.ToString("D2"),512,384);
                        walks.Add(string.Join("\t",site,F(flat.CameraAngle),F(Feet.x),F(Feet.y),F(anchor.x),F(anchor.y)));
                    }
                    Photo(2*k);
                    Press(walk,Key.E);yield return null;Press(walk);
                    int n=1;
                    while(Mathf.DeltaAngle(k*45,flat.CameraAngle)<20 && n++<50)
                    {
                        var last=Feet;yield return null;distance+=Vector2.Distance(last,Feet);
                    }
                    Photo(2*k+1);
                    while(Mathf.Abs(Mathf.DeltaAngle((k+1)*45,flat.CameraAngle))>.1f && n++<60)
                    {
                        var last=Feet;yield return null;distance+=Vector2.Distance(last,Feet);
                    }
                    if(n>=60)throw new InvalidDataException("Camera failed to settle at "+site);
                    Press();yield return null;yield return null;
                }
                if(distance<12)throw new InvalidDataException("Visitor never walked at "+site);
                Debug.Log("FORD_SPATIAL_WALK "+site+" "+F(distance));
            }
            File.WriteAllLines(Path.Combine(output,"walk.tsv"),walks);
            var checkpoints=CheckFormerIntersections();
            while(checkpoints.MoveNext())yield return checkpoints.Current;
        }
    }
}
