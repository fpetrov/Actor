using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation.FordOrbit
{
    /// <summary>Eight retouched drawings share one physical support, including its openings and depth.</summary>
    public sealed class FordOrbitCels : MonoBehaviour
    {
        const string Folder = "FordOrbit/Cels/";

        [Serializable]
        sealed class Drawings
        {
            public float pixelsPerUnit;
            public ViewSet[] views;
        }

        [Serializable]
        sealed class ViewSet
        {
            public string name, texture;
            public int width, height;
            public float pivotX, pivotY;
        }

        sealed class Site
        {
            public MeshRenderer[] parts;
            public Material[] references;
            public Material paint;
            public GameObject trim;
        }

        readonly Dictionary<string, Site> sites = new();
        public int Count => sites.Count;
        public Material GetPaint(string landmark) => sites[landmark].paint;

        public void Initialize(FordOrbitWorld world)
        {
#if UNITY_EDITOR
            // The capture pass can run from a clean checkout before the first cel export.
            if (Array.IndexOf(Environment.GetCommandLineArgs(), "-fordOrbitBake") >= 0) return;
#endif
            var manifest = Resources.Load<TextAsset>(Folder + "Drawings");
            if (!manifest) throw new InvalidOperationException("Missing Ford Orbit cel registration.");
            var drawings = JsonUtility.FromJson<Drawings>(manifest.text);
            if (drawings?.views == null || drawings.views.Length != 8 || drawings.pixelsPerUnit <= 0)
                throw new InvalidOperationException("Ford Orbit needs eight registered landmark drawings.");

            foreach (ViewSet view in drawings.views)
            {
                bool bridge = view.name == "Reeve's bridge";
                var group = world.Root.Find(bridge ? "Water meadow/" + view.name : view.name);
                if (!group) throw new InvalidOperationException("Missing model for cel " + view.name);
                var parts = group.GetComponentsInChildren<MeshRenderer>();
                if (parts.Length == 0) throw new InvalidOperationException("Empty support for " + view.name);
                Vector3 foot = group.position;
                if (bridge)
                {
                    foot = parts[0].bounds.center;
                    foot.y = world.Surface(foot.x, foot.z);
                }
                var paint = CreatePaint(view.texture,view.name,view.width,view.height,view.pivotX,view.pivotY,drawings.pixelsPerUnit);
                paint.SetVector("_Foot",foot);
                paint.SetFloat("_IsBridge", bridge ? 1 : 0);

                var site = new Site { parts = parts, references = new Material[parts.Length], paint = paint };
                site.trim=FordOrbitCelTrim.Add(group,foot,paint,view.width,view.height,view.pivotX,view.pivotY,drawings.pixelsPerUnit);
                sites.Add(view.name, site);
                for (int i = 0; i < parts.Length; i++)
                {
                    site.references[i] = parts[i].sharedMaterial;
                    parts[i].sharedMaterial = paint;
                }
            }
        }

        internal static Material CreatePaint(string texture, string label, int width, int height,
            float pivotX, float pivotY, float pixelsPerUnit)
        {
            var color = Resources.Load<Texture2D>(Folder + texture);
            var depth = Resources.Load<Texture2D>(Folder + texture + "-Depth");
            if (!color || !depth || color.width != width*4 || color.height != height*2 ||
                depth.width != color.width || depth.height != color.height)
                throw new InvalidOperationException("Cel/depth sheets disagree with registration for " + label);
            var paint = new Material(Resources.Load<Shader>("FordOrbit/PaintedCels"))
                { name = label + " • Aseprite cels", mainTexture = color };
            paint.SetTexture("_ViewDepth",depth);
            paint.SetTexture("_Cutouts",Resources.Load<Texture2D>("FordOrbit/Workshop"));
            paint.SetVector("_Frame",new Vector4(width,height,pivotX,height-pivotY));
            paint.SetFloat("_PixelsPerUnit",pixelsPerUnit);
            return paint;
        }

#if UNITY_EDITOR
        // Used to photograph a fresh underdrawing when the model changes.
        public void ShowReference(bool show)
        {
            foreach (var site in sites.Values)
            {
                if(site.trim) site.trim.SetActive(!show);
                for (int i = 0; i < site.parts.Length; i++)
                    site.parts[i].sharedMaterial = show ? site.references[i] : site.paint;
            }
        }
#endif

        void OnDestroy()
        {
            foreach (var site in sites.Values)
                if (site.paint) Destroy(site.paint);
            sites.Clear();
        }
    }
}
