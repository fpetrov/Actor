using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEngine;
using Object = UnityEngine.Object;

namespace Actor.Presentation.FordFlat.Editor
{
    internal static class FordFlatDrawingReview
    {
        // Reuse the placed sprites and their real materials, including both bridge rails.
        // Only the camera mask and the capture background change for this contact sheet.
        internal static void Capture(FordVillage village, FordFlatVillage flat, string folder, int step)
        {
            Directory.CreateDirectory(folder);
            var camera=village.villageCamera;
            var all=Object.FindObjectsByType<SpriteRenderer>(FindObjectsSortMode.None);
            var subjects=all.Where(r=>flat.TryGetFrame(r.name,0,out _))
                .GroupBy(r=>r.name).Select(g=>g.OrderBy(r=>r.flipX).First()).OrderBy(r=>r.name).ToArray();
            if(subjects.Length!=flat.DrawingCount)
                throw new InvalidDataException($"Found {subjects.Length} rendered directional objects, expected {flat.DrawingCount}.");
            const int layer=30, width=224, height=240;
            var prior=camera.targetTexture;
            var active=RenderTexture.active;
            var position=camera.transform.position;
            var size=camera.orthographicSize;
            var rect=camera.rect;
            var mask=camera.cullingMask;
            var clear=camera.clearFlags;
            var background=camera.backgroundColor;
            var target=RenderTexture.GetTemporary(width,height,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.sRGB);
            var photo=new Texture2D(width,height,TextureFormat.RGB24,false);
            var contact=new Texture2D(width*4,height*6,TextureFormat.RGB24,false);
            try
            {
                camera.targetTexture=target;
                camera.rect=new Rect(0,0,1,1);
                camera.cullingMask=1<<layer;
                camera.clearFlags=CameraClearFlags.SolidColor;
                camera.backgroundColor=new Color(.19f,.17f,.20f);
                camera.orthographicSize=height/(2f*32);
                for(int i=0;i<subjects.Length;i++)
                {
                    var subject=subjects[i];
                    var parts=new List<SpriteRenderer>{subject};
                    if(subject.name is "Footbridge" or "RepairBridge")
                        parts.AddRange(all.Where(r=>r.name.StartsWith(subject.name+" ") && r.transform.parent==subject.transform.parent
                            && ((Vector2)(r.transform.position-subject.transform.position)).sqrMagnitude<.001f));
                    parts=parts.SelectMany(r=>r.GetComponentsInChildren<SpriteRenderer>()).Distinct().ToList();
                    var layers=parts.Select(r=>r.gameObject.layer).ToArray();
                    try
                    {
                        foreach(var r in parts) r.gameObject.layer=layer;
                        var centre=subject.sprite.bounds.center;
                        if(subject.flipX) centre.x=-centre.x;
                        var world=subject.transform.TransformPoint(centre);
                        camera.transform.position=new Vector3(world.x,world.y,position.z);
                        camera.Render();
                        RenderTexture.active=target;
                        photo.ReadPixels(new Rect(0,0,width,height),0,0);
                        photo.Apply();
                        var pixels=photo.GetPixels32();
                        var bg=pixels[0];
                        if(pixels.Count(c=>Math.Abs(c.r-bg.r)+Math.Abs(c.g-bg.g)+Math.Abs(c.b-bg.b)>16)<20 ||
                            pixels.Any(c=>c.r>210 && c.g<30 && c.b>210))
                            throw new InvalidDataException("Missing drawing or error material in "+subject.name+" at "+flat.CameraAngle);
                        contact.SetPixels32((i%4)*width,(5-i/4)*height,width,height,pixels);
                        var dir=Path.Combine(folder,subject.name);
                        Directory.CreateDirectory(dir);
                        File.WriteAllBytes(Path.Combine(dir,step.ToString("D3")+".png"),photo.EncodeToPNG());
                    }
                    finally
                    {
                        for(int j=0;j<parts.Count;j++) parts[j].gameObject.layer=layers[j];
                    }
                }
                contact.Apply();
                File.WriteAllBytes(Path.Combine(folder,"bearing-"+step.ToString("D3")+".png"),contact.EncodeToPNG());
            }
            finally
            {
                camera.transform.position=position;camera.rect=rect;camera.cullingMask=mask;camera.orthographicSize=size;
                camera.backgroundColor=background;camera.clearFlags=clear;camera.targetTexture=prior;RenderTexture.active=active;
                RenderTexture.ReleaseTemporary(target);
                Object.DestroyImmediate(photo);Object.DestroyImmediate(contact);
            }
        }
    }
}
