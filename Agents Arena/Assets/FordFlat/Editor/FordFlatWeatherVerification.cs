using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using Object = UnityEngine.Object;

namespace Actor.Presentation.FordFlat.Editor
{
    // Run synchronously inside the live flat scene so every capture samples the same game tick.
    internal static class FordFlatWeatherVerification
    {
        const int Width = 384, Height = 240, WalkRight = 24, WalkUp = 8;
        const float Clock = 34.62f;
        static readonly string[] Modes = { "rain", "fog", "blizzard", "storm" };
        static readonly int Air = Shader.PropertyToID("_FordAir"), Axes = Shader.PropertyToID("_FordViewAxes");
        static readonly int Viewer = Shader.PropertyToID("_FordViewer"), Strike = Shader.PropertyToID("_FordStrike");

        public static void Check(FordVillage village, string output)
        {
            SpriteRenderer veil = null;
            foreach (var r in village.GetComponentsInChildren<SpriteRenderer>(true))
                if (r.name == "Night air") { veil = r; break; }
            if (!veil || veil.name != "Night air") throw new InvalidDataException("Missing night air renderer.");
            var material = veil.sharedMaterial;
            var cameraObject = new GameObject("Weather verification camera");
            var camera = cameraObject.AddComponent<Camera>();
            camera.enabled = false;
            var target = RenderTexture.GetTemporary(Width,Height,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.Linear);
            var photo = new Texture2D(Width,Height,TextureFormat.RGBA32,false,true);
            var priorActive = RenderTexture.active;
            var wasOn = veil.enabled;
            int oldLayer = veil.gameObject.layer;
            float oldTime = material.GetFloat("_DriftClock");
            var air = Shader.GetGlobalVector(Air);
            var axes = Shader.GetGlobalVector(Axes);
            var viewer = Shader.GetGlobalVector(Viewer);
            var strike = Shader.GetGlobalVector(Strike);
            var rows = new List<string> { "yaw\tweather\twalk_error_fraction\texchanged_pixels\tanimated_pixels\tnear_r\tfar_r" };
            string report = Path.Combine(output,"weather-checks.tsv");
            try
            {
                Directory.CreateDirectory(output);
                float ppu = material.GetFloat("_PixelsPerUnit");
                camera.orthographic = true;
                camera.orthographicSize = Height/(2*ppu);
                camera.targetTexture = target;
                camera.clearFlags = CameraClearFlags.SolidColor;
                camera.backgroundColor = Color.black;
                camera.allowHDR = camera.allowMSAA = false;
                camera.cullingMask = 1 << 31;
                veil.gameObject.layer = 31;
                veil.enabled = true;
                Vector2 origin = new(825.23f, 770.17f);
                Color32[] Capture()
                {
                    camera.Render();
                    RenderTexture.active = target;
                    photo.ReadPixels(new Rect(0,0,Width,Height),0,0,false);
                    return photo.GetPixels32();
                }
                void Look(Vector2 feet)
                {
                    camera.transform.position = new Vector3(feet.x/ppu,-feet.y/ppu,village.villageCamera.transform.position.z);
                    Shader.SetGlobalVector(Viewer,new Vector4(feet.x,feet.y,Clock,0));
                }
                for (int step=0;step<16;step++)
                {
                    float yaw=step*22.5f;
                    camera.transform.rotation=Quaternion.Euler(0,0,yaw);
                    var right=camera.transform.right;
                    var up=camera.transform.up;
                    Shader.SetGlobalVector(Axes,new Vector4(right.x,right.y,0,0));
                    Vector2 MapOffset(Vector3 world) => new(world.x,-world.y);
                    Vector2 walk = MapOffset(right*WalkRight+up*WalkUp);
                    Vector2 impact = origin+MapOffset(right*55-up*12);
                    for(int mode=0;mode<Modes.Length;mode++)
                    {
                        Vector4 weather=Vector4.zero;
                        weather[mode]=1;
                        Shader.SetGlobalVector(Air,weather);
                        Shader.SetGlobalVector(Strike,Vector4.zero);
                        material.SetFloat("_DriftClock",Clock);
                        Look(origin);
                        var still=Capture();
                        Look(origin+walk);
                        var walked=Capture();
                        // At full distance the visibility mask is saturated. Reprojecting the
                        // overlapping ground must recover its identical fog, drops and flakes.
                        int samples=0,errors=0,exchanged=0,animated=0;
                        for(int y=2;y<Height-WalkUp-2;y++)
                            for(int x=2;x<Width-WalkRight-2;x++)
                            {
                                if(Radius(x,y)<135 || Radius(x+WalkRight,y+WalkUp)<135) continue;
                                var shifted=still[(y+WalkUp)*Width+x+WalkRight];
                                var current=walked[y*Width+x];
                                if(Difference(shifted,current)>7) errors++;
                                if(Difference(still[y*Width+x],current)>7) exchanged++;
                                samples++;
                            }
                        material.SetFloat("_DriftClock",Clock+.29f);
                        var later=Capture();
                        for(int i=0;i<later.Length;i++)
                            if(Difference(walked[i],later[i])>3) animated++;
                        float near=Mean(still,true),far=Mean(still,false);
                        string where=Modes[mode]+" at "+yaw+" degrees";
                        rows.Add(FormattableString.Invariant($"{yaw}\t{Modes[mode]}\t{(float)errors/samples:F5}\t{exchanged}\t{animated}\t{near:F2}\t{far:F2}"));
                        Require(samples>2000 && errors<samples*.009f,where+" slid across the ground during walking ("+errors+"/"+samples+")");
                        Require(exchanged>samples*.01f && animated>120,where+" disappeared or froze");
                        Require(far>near+1,where+" lost its visibility clearing around the traveller");
                        if(mode==1)
                        {
                            material.SetFloat("_DriftClock",Clock);
                            Look(origin);
                            Shader.SetGlobalVector(Viewer,new Vector4(origin.x+500,origin.y+500,Clock,0));
                            VerifyFogOpening(still,Capture(),where);
                        }
                        if(mode==3)
                        {
                            material.SetFloat("_DriftClock",Clock);
                            Shader.SetGlobalVector(Strike,new Vector4(impact.x,impact.y,.94f,19));
                            Look(origin);
                            VerifyBolt(still,Capture(),Width/2+55,Height/2-12,where);
                            Look(origin+walk);
                            VerifyBolt(walked,Capture(),Width/2+55-WalkRight,Height/2-12-WalkUp,where);
                        }
                    }
                }
            }
            finally
            {
                Shader.SetGlobalVector(Axes,axes); Shader.SetGlobalVector(Viewer,viewer);
                Shader.SetGlobalVector(Air,air); Shader.SetGlobalVector(Strike,strike);
                veil.gameObject.layer=oldLayer; veil.enabled=wasOn; material.SetFloat("_DriftClock",oldTime);
                camera.targetTexture=null;
                RenderTexture.active=priorActive;
                RenderTexture.ReleaseTemporary(target);
                Object.DestroyImmediate(cameraObject);
                Object.DestroyImmediate(photo);
                File.WriteAllLines(report,rows);
            }
        }

        static int Difference(Color32 a,Color32 b) =>
            Math.Abs(a.r-b.r)+Math.Abs(a.g-b.g)+Math.Abs(a.b-b.b);

        static float Radius(int x,int y)
        {
            int dx=x-Width/2, dy=y-Height/2-12;
            return Mathf.Sqrt(dx*dx+dy*dy);
        }

        static float Mean(Color32[] pixels,bool near)
        {
            int count=0,total=0;
            for(int y=0;y<Height;y+=2)
                for(int x=0;x<Width;x+=2)
                {
                    var radius=Radius(x,y);
                    if(near ? radius>15 : radius<138) continue;
                    total+=pixels[y*Width+x].r;
                    count++;
                }
            return (float)total/count;
        }

        static void VerifyFogOpening(Color32[] traveller,Color32[] unobstructed,string where)
        {
            // Divide out the independently painted fog banks. Its clearing should favour the
            // traveller's face (twelve pixels above the feet) throughout a camera turn.
            float top=0,bottom=0;
            int samples=0;
            for(int dy=46;dy<65;dy++)
                for(int dx=-24;dx<=24;dx++)
                {
                    int above=(Height/2+dy)*Width+Width/2+dx;
                    int below=(Height/2-dy)*Width+Width/2+dx;
                    top+=(float)traveller[above].b/Math.Max(1,(int)unobstructed[above].b);
                    bottom+=(float)traveller[below].b/Math.Max(1,(int)unobstructed[below].b);
                    samples++;
                }
            Require((bottom-top)/samples>.13f,where+" visibility opening moved away from the head");
        }

        static void VerifyBolt(Color32[] before,Color32[] flash,int x,int y,string where)
        {
            int foot=0,sky=0,below=0;
            for(int dy=-26;dy<45;dy++)
                for(int dx=-25;dx<25;dx++)
                {
                    int i=(y+dy)*Width+x+dx;
                    if(flash[i].b-before[i].b<35) continue;
                    if(Math.Abs(dx)<=5 && Math.Abs(dy)<=4) foot++;
                    if(dy>26) sky++;
                    if(dy< -18) below++;
                }
            Require(foot>=6 && sky>=8 && below<4,where+" lightning left its landing point or inverted (foot/sky/below "+foot+"/"+sky+"/"+below+")");
        }

        static void Require(bool value,string problem)
        {
            if(!value) throw new InvalidDataException(problem);
        }
    }
}
