using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using Object = UnityEngine.Object;

namespace Actor.Presentation.FordFlat.Editor
{
    // Render scripted headings through the real sprite materials on the graphics device.
    // Keep simulation time fixed so weather, lighting and idle animation cannot move an edge.
    [InitializeOnLoad]
    public static class FordFlatTurnVerification
    {
        const string Pending = "FordFlatTurnVerification.Active";
        const int Side = 416;
        static FordFlatTurnVerification() => EditorApplication.update += Tick;

        public static void Run()
        {
            EditorSceneManager.OpenScene(FordFlatBuild.Scene);
            SessionState.SetBool(Pending,true);
            EditorApplication.delayCall += EditorApplication.EnterPlaymode;
        }

        static void Tick()
        {
            if (!SessionState.GetBool(Pending,false) || !EditorApplication.isPlaying || Time.frameCount<6) return;
            SessionState.SetBool(Pending,false);
            try { Measure(); EditorApplication.Exit(0); }
            catch(Exception e) { Debug.LogException(e); EditorApplication.Exit(1); }
        }

        static void MeasureFrameTime(string folder)
        {
            var flat=Object.FindAnyObjectByType<FordFlatVillage>();
            var village=Object.FindAnyObjectByType<FordVillage>();
            var cam=village.villageCamera;
            var setAngle=typeof(FordFlatVillage).GetMethod("SetAngle",BindingFlags.Instance|BindingFlags.NonPublic);
            var pose=typeof(FordFlatVillage).GetMethod("Pose",BindingFlags.Instance|BindingFlags.NonPublic);
            var target=RenderTexture.GetTemporary(1280,800,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.sRGB);
            var pixel=new Texture2D(1,1,TextureFormat.RGBA32,false);
            cam.targetTexture=target;
            var clock=new System.Diagnostics.Stopwatch();
            var rows=new List<string>{"mode\tyaw\trender_and_readback_ms"};
            for(int run=0;run<3;run++)
            {
                for(int i=0;i<64;i++)
                {
                    float yaw=run==1 ? (i%8)*45 : (i*5.625f+.75f);
                    var up=Quaternion.Euler(0,0,yaw);
                    float c=Mathf.Cos(yaw*Mathf.Deg2Rad),s=Mathf.Sin(yaw*Mathf.Deg2Rad);
                    setAngle.Invoke(flat,new object[]{yaw});
                    pose.Invoke(flat,new object[]{c,s,up});
                    cam.transform.rotation=up;
                    Shader.SetGlobalVector("_FordViewAxes",new Vector4(c,s,0,0));
                    clock.Restart();
                    cam.Render();
                    RenderTexture.active=target;
                    pixel.ReadPixels(new Rect(640,400,1,1),0,0,false);
                    clock.Stop();
                    if(run>0)rows.Add(string.Format(CultureInfo.InvariantCulture,"{0}\t{1:F3}\t{2:F3}",
                        run==1 ? "settled" : "turning",yaw,clock.Elapsed.TotalMilliseconds));
                }
            }
            File.WriteAllLines(Path.Combine(folder,"render-timing.tsv"),rows);
            RenderTexture.active=null;cam.targetTexture=null;RenderTexture.ReleaseTemporary(target);Object.DestroyImmediate(pixel);
            Debug.Log("FORD_FRAME_TIME "+SystemInfo.graphicsDeviceName+" 1280x800 "+(rows.Count-1));
        }

        static void Measure()
        {
            var args=Environment.GetCommandLineArgs();
            string folder=args[Array.IndexOf(args,"-fordTurnProof")+1];
            Directory.CreateDirectory(folder);
            if (args.Contains("-fordTurnPerformance")) {MeasureFrameTime(folder);return;}
            if (args.Contains("-fordTurnEdges")) {FordFlatEdgeVerification.Measure(folder);return;}
            var flat=Object.FindAnyObjectByType<FordFlatVillage>();
            var village=Object.FindAnyObjectByType<FordVillage>();
            var cam=village.villageCamera;
            var renderers=Object.FindObjectsByType<SpriteRenderer>(FindObjectsSortMode.None);
            var setAngle=typeof(FordFlatVillage).GetMethod("SetAngle",BindingFlags.Instance|BindingFlags.NonPublic);
            var pose=typeof(FordFlatVillage).GetMethod("Pose",BindingFlags.Instance|BindingFlags.NonPublic);
            var tex=RenderTexture.GetTemporary(Side,Side,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.sRGB);
            var photo=new Texture2D(Side,Side,TextureFormat.RGBA32,false);
            cam.targetTexture=tex; cam.cullingMask=1<<30;
            cam.clearFlags=CameraClearFlags.SolidColor; cam.backgroundColor=Color.clear;
            cam.orthographicSize=Side/(2*32f*2);
            var lines=new List<string>{"object\tflip\tyaw\tcx\tcy\tarea\tchanged_area\tchanged_ink"};
            var culture=CultureInfo.InvariantCulture;
            bool full=args.Contains("-fordTurnAll");
            var subjects=full ? renderers.Where(r=>flat.TryGetFrame(r.name,0,out _)).Select(r=>r.name).Distinct().OrderBy(n=>n).ToArray() :
                new[]{"HerbCottage","Cart","Well","RepairBridge","Watermill"};
            var seams=full ? Enumerable.Range(0,16).Select(i=>i*22.5f-1.5f).ToArray() : new[]{-3f,19.5f,42f,87f};
            foreach(var name in subjects)
            {
                var sample=renderers.Where(r=>r.name==name).OrderBy(r=>r.flipX).First();
                var anchor=sample.transform.position;
                var centre=sample.sprite.bounds.center;
                var parts=new List<SpriteRenderer>{sample};
                if(name is "RepairBridge" or "Footbridge") parts.AddRange(renderers.Where(r=>r.name.StartsWith(name+" ") && ((Vector2)(r.transform.position-anchor)).sqrMagnitude<.001f));
                var inkLayers=parts.SelectMany(r=>r.GetComponentsInChildren<SpriteRenderer>(true))
                    .Where(r=>parts.Contains(r) || r.name=="Paint edge").Distinct().ToArray();
                foreach(var part in inkLayers) part.gameObject.layer=30;
                bool oldFlip=sample.flipX;
                foreach(bool flipped in name=="HerbCottage" ? new[]{false,true}:new[]{false})
                {
                    sample.flipX=flipped;
                    foreach(float first in seams)
                    {
                        Color32[] prior=null;
                        // 45°/s at 120 fps through each critical seam, in both mirror conventions.
                        for(int frame=0;frame<=(full ? 8 : 16);frame++)
                        {
                            float yaw=first+frame*.375f;
                            float c=Mathf.Cos(yaw*Mathf.Deg2Rad),s=Mathf.Sin(yaw*Mathf.Deg2Rad);
                            var up=Quaternion.Euler(0,0,yaw);
                            setAngle.Invoke(flat,new object[]{yaw});
                            pose.Invoke(flat,new object[]{c,s,up});
                            Shader.SetGlobalVector("_FordViewAxes",new Vector4(c,s,0,0));
                            cam.transform.rotation=up;
                            var viewCentre=anchor+up*new Vector3(flipped ? -centre.x : centre.x,centre.y,0);
                            cam.transform.position=new Vector3(viewCentre.x,viewCentre.y,-10);
                            cam.Render();RenderTexture.active=tex;
                            photo.ReadPixels(new Rect(0,0,Side,Side),0,0);photo.Apply();
                            var pixels=photo.GetPixels32();
                            double weight=0,cx=0,cy=0,edgeDelta=0,inkDelta=0;
                            for(int i=0;i<pixels.Length;i++)
                            {
                                double a=pixels[i].a/255d;
                                cx+=(i%Side+.5)*a;cy+=(i/Side+.5)*a;weight+=a;
                                if(prior==null) continue;
                                edgeDelta+=Math.Abs(pixels[i].a-prior[i].a)/255d;
                                inkDelta+=(Math.Abs(pixels[i].r-prior[i].r)+Math.Abs(pixels[i].g-prior[i].g)+Math.Abs(pixels[i].b-prior[i].b))/765d;
                            }
                            if(weight<100 || weight>Side*Side*.85) throw new InvalidOperationException("Unexpected silhouette: "+name+" "+weight);
                            lines.Add(string.Format(culture,"{0}\t{1}\t{2:F3}\t{3:F5}\t{4:F5}\t{5:F2}\t{6:F3}\t{7:F3}",name,flipped,yaw,cx/weight,cy/weight,weight,edgeDelta,inkDelta));
                            if(!flipped && name=="Cart" && first==19.5f) File.WriteAllBytes(Path.Combine(folder,"cart-"+frame.ToString("D2")+".png"),photo.EncodeToPNG());
                            prior=pixels;
                        }
                    }
                }
                sample.flipX=oldFlip;
                foreach(var part in inkLayers) part.gameObject.layer=0;
            }
            File.WriteAllLines(Path.Combine(folder,"motion.tsv"),lines);
            RenderTexture.active=null;cam.targetTexture=null;RenderTexture.ReleaseTemporary(tex);
            Object.DestroyImmediate(photo);
            Debug.Log("FORD_TURN_MEASURED "+(lines.Count-1)+" frames");
        }
    }
}
