using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEngine;
using Object=UnityEngine.Object;

namespace Actor.Presentation.FordFlat.Editor
{
    internal static class FordFlatEdgeVerification
    {
        internal static void Measure(string output)
        {
            const int side=384;
            var flat=Object.FindAnyObjectByType<FordFlatVillage>();
            var village=Object.FindAnyObjectByType<FordVillage>();
            var cam=village.villageCamera;
            var all=Object.FindObjectsByType<SpriteRenderer>(FindObjectsSortMode.None);
            SpriteRenderer Nearest(string name,int x,int y) => all.Where(r=>r.name==name)
                .OrderBy(r=>Vector2.Distance(r.transform.position,new Vector2(x/32f,-y/32f))).First();
            var setAngle=typeof(FordFlatVillage).GetMethod("SetAngle",BindingFlags.Instance|BindingFlags.NonPublic);
            var pose=typeof(FordFlatVillage).GetMethod("Pose",BindingFlags.Instance|BindingFlags.NonPublic);
            var target=RenderTexture.GetTemporary(side,side,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.sRGB);
            var photo=new Texture2D(side,side,TextureFormat.RGBA32,false);
            cam.targetTexture=target;cam.orthographicSize=side/(2*32f*2);
            cam.cullingMask=1<<30;cam.clearFlags=CameraClearFlags.SolidColor;cam.backgroundColor=Color.clear;
            Color32[] Capture()
            {
                cam.Render();RenderTexture.active=target;photo.ReadPixels(new Rect(0,0,side,side),0,0);photo.Apply();
                return photo.GetPixels32();
            }
            void Save(Color32[] pix,string file)
            {
                photo.SetPixels32(pix);photo.Apply();File.WriteAllBytes(file,photo.EncodeToPNG());
            }
            static SpriteRenderer[] Ink(SpriteRenderer body) => body.GetComponentsInChildren<SpriteRenderer>(true)
                .Where(r=>r==body || r.name=="Paint edge").ToArray();
            static void Visible(SpriteRenderer[] layers,bool[] active,bool visible)
            {
                for(int i=0;i<layers.Length;i++) layers[i].enabled=visible && active[i];
            }
            static void Layer(SpriteRenderer[] layers,int layer,Color color)
            {
                foreach(var ink in layers) {ink.gameObject.layer=layer;ink.color=color;}
            }
            static void Order(SpriteRenderer body,SpriteRenderer[] layers,int order)
            {
                foreach(var layer in layers) layer.sortingOrder=layer==body ? order : 8000+order;
            }
            var lines=new List<string>{"pair\tyaw\toverlap\tsoft_overlap\torder_rgb_diff\torder_rgb_diff_opaque\tholes_ab\tholes_ba\tlost_coverage_ab\tlost_coverage_ba\tmax_alpha_loss"};
            foreach(var group in new[]{(Nearest("Well",560,666),Nearest("Fence",539,687)),(Nearest("HerbCottage",1002,855),Nearest("Well",1034,901)),
                (Nearest("Bakehouse",820,693),Nearest("Cart",813,776))})
            {
                var a=group.Item1;var b=group.Item2;
                string folder=Path.Combine(output,a.name+"-"+b.name);
                Directory.CreateDirectory(folder);
                if(a.name=="Bakehouse")
                {
                    // Use the original smoke animation's conspicuous plume in every exposure.
                    var binding=typeof(FordFlatVillage).GetField("byRenderer",BindingFlags.Instance|BindingFlags.NonPublic);
                    var item=((System.Collections.IDictionary)binding.GetValue(flat))[a];
                    item.GetType().GetField("phase").SetValue(item,5);
                }
                var aLayers=Ink(a);var bLayers=Ink(b);
                Layer(aLayers,30,new Color(1,.12f,.04f,1));
                Layer(bLayers,30,new Color(.08f,1,.18f,1));
                int worst=-1;
                for(int i=0;i<72;i++)
                {
                    float yaw=i*5f;
                    float c=Mathf.Cos(yaw*Mathf.Deg2Rad),s=Mathf.Sin(yaw*Mathf.Deg2Rad);
                    var up=Quaternion.Euler(0,0,yaw);
                    setAngle.Invoke(flat,new object[]{yaw});
                    pose.Invoke(flat,new object[]{c,s,up});
                    Shader.SetGlobalVector("_FordViewAxes",new Vector4(c,s,0,0));
                    cam.transform.rotation=up;
                    var centre=(a.transform.position+b.transform.position)*.5f+up*new Vector3(0,20/32f,0);
                    if(a.name=="Bakehouse") centre=a.transform.position+up*new Vector3(0,64/32f,0);
                    cam.transform.position=new Vector3(centre.x,centre.y,-10);
                    var aActive=aLayers.Select(ink=>ink.enabled).ToArray();
                    var bActive=bLayers.Select(ink=>ink.enabled).ToArray();
                    Order(a,aLayers,500);Order(b,bLayers,501);
                    Visible(bLayers,bActive,false);var onlyA=Capture();
                    Visible(aLayers,aActive,false);Visible(bLayers,bActive,true);var onlyB=Capture();
                    Visible(aLayers,aActive,true);
                    var ab=Capture();
                    Order(a,aLayers,502);var ba=Capture();
                    int overlap=0,soft=0,diff=0,opaqueDiff=0,holesAB=0,holesBA=0,maxLoss=0;
                    double lostAB=0,lostBA=0;
                    for(int px=0;px<ab.Length;px++)
                    {
                        int aa=onlyA[px].a,bb=onlyB[px].a;
                        if(aa==0||bb==0) continue;
                        overlap++;
                        if(aa<254||bb<254)soft++;
                        var p=ab[px];var q=ba[px];
                        if(Math.Abs(p.r-q.r)+Math.Abs(p.g-q.g)+Math.Abs(p.b-q.b)>10)
                        {
                            diff++;
                            if(aa==255&&bb==255) opaqueDiff++;
                        }
                        int alpha=Mathf.RoundToInt(aa+bb-aa*bb/255f);
                        int da=alpha-p.a,db=alpha-q.a;
                        if(da>4)holesAB++;
                        if(db>4)holesBA++;
                        maxLoss=Math.Max(maxLoss,Math.Max(da,db));
                        lostAB+=Math.Max(da,0)/255d;lostBA+=Math.Max(db,0)/255d;
                    }
                    lines.Add(string.Format(CultureInfo.InvariantCulture,"{0}\t{1}\t{2}\t{3}\t{4}\t{5}\t{6}\t{7}\t{8:F2}\t{9:F2}\t{10}",
                        a.name+"-"+b.name,yaw,overlap,soft,diff,opaqueDiff,holesAB,holesBA,lostAB,lostBA,maxLoss));
                    if(diff>worst)
                    {
                        Save(onlyA,Path.Combine(folder,"a.png"));Save(onlyB,Path.Combine(folder,"b.png"));
                        Save(ab,Path.Combine(folder,"ab.png"));Save(ba,Path.Combine(folder,"ba.png"));
                        File.WriteAllText(Path.Combine(folder,"angle.txt"),yaw.ToString(CultureInfo.InvariantCulture));
                        worst=diff;
                    }
                }
                Layer(aLayers,0,Color.white);Layer(bLayers,0,Color.white);
            }
            File.WriteAllLines(Path.Combine(output,"edges.tsv"),lines);
            cam.targetTexture=null;RenderTexture.active=null;RenderTexture.ReleaseTemporary(target);Object.DestroyImmediate(photo);
            Debug.Log("FORD_EDGES_MEASURED "+(lines.Count-1)+" paired rotations");
        }
    }
}
