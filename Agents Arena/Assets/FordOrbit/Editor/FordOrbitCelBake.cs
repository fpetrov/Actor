using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using Object = UnityEngine.Object;

namespace Actor.Presentation.FordOrbit.Editor
{
    /// <summary>Capture neutral construction drawings and a surface register for eight Aseprite cels.</summary>
    [InitializeOnLoad]
    public static class FordOrbitCelBake
    {
        const string Pending = "FordOrbit.CelBake";
        const int Layer = 30;
        const int BridgeOak = 25;
        const float DepthRange = 12f;

        [Serializable]
        class Drawings
        {
            public int pixelsPerUnit;
            public View[] views;
        }
        [Serializable]
        class View
        {
            public string name, texture;
            public int width, height, pivotX, pivotY;
        }

        static FordOrbitCelBake() => EditorApplication.update += Tick;

        public static void Run()
        {
            if (!Application.isBatchMode || Array.IndexOf(Environment.GetCommandLineArgs(), "-fordOrbitBake") < 0)
                throw new InvalidOperationException(
                    "Supply -fordOrbitBake <output directory> in a separate batch editor.");
            EditorSceneManager.OpenScene("Assets/FordOrbit/Scenes/FordOrbitVillage.unity");
            SessionState.SetBool(Pending, true);
            EditorApplication.delayCall += EditorApplication.EnterPlaymode;
        }

        static void Tick()
        {
            if (!SessionState.GetBool(Pending, false) || !EditorApplication.isPlaying || Time.frameCount < 3)
                return;
            SessionState.SetBool(Pending, false);
            try
            {
                string[] args = Environment.GetCommandLineArgs();
                string folder = args[Array.IndexOf(args, "-fordOrbitBake") + 1];
                Directory.CreateDirectory(folder);
                var world = Object.FindFirstObjectByType<FordOrbitWorld>();
                var layouts =
                    JsonUtility.FromJson<Drawings>(Resources.Load<TextAsset>("FordOrbit/Cels/Drawings").text);
                var all = world.Root.GetComponentsInChildren<Transform>();
                // Keep the gold pigment of glass, but never paint a switchable light into a cel.
                Shader.SetGlobalInteger("_FordOrbitWindowCount", 0);
                Shader.SetGlobalInteger("_FordOrbitLampCount", 0);
                Shader.SetGlobalVectorArray("_FordOrbitBraziers", new Vector4[3]);
                Shader.SetGlobalVector("_FordOrbitHandLight", Vector4.zero);
                var workshop = new Texture2D(2, 2, TextureFormat.RGBA32, false);
                if (!workshop.LoadImage(File.ReadAllBytes("Assets/FordOrbit/Resources/FordOrbit/Workshop.png")))
                    throw new InvalidDataException("Could not read the workshop cutouts.");
                var pigments = workshop.GetPixels32();
                foreach (View view in layouts.views)
                    Capture(folder, view, layouts.pixelsPerUnit, world, all.Single(t => t.name == view.name),
                            pigments);
                var unlit = all.Single(t => t.name == "Bridge approach oil brazier");
                var brazier = new View { name = unlit.name,
                                         texture = "BrazierStand",
                                         width = FordOrbitTorches.StandWidth,
                                         height = FordOrbitTorches.StandHeight,
                                         pivotX = FordOrbitTorches.StandPivotX,
                                         pivotY = FordOrbitTorches.StandPivotY };
                Capture(folder, brazier, FordOrbitTorches.StandPixelsPerUnit, world, unlit, pigments,
                        unlit.eulerAngles.y);
                Object.DestroyImmediate(workshop);
                Debug.Log("FORD_CEL_BAKE 72 registered colour, material and depth views.");
                EditorApplication.Exit(0);
            }
            catch (Exception e)
            {
                Debug.LogException(e);
                EditorApplication.Exit(1);
            }
        }

        static void Capture(string folder, View view, int ppm, FordOrbitWorld world, Transform root,
                            Color32[] pigments, float modelYaw = 0)
        {
            var objects = root.GetComponentsInChildren<MeshRenderer>().Where(r => r.enabled).ToArray();
            Bounds bounds = objects[0].bounds;
            foreach (var r in objects)
                bounds.Encapsulate(r.bounds);
            bool bridge = view.name == "Reeve's bridge";
            Vector3 foot =
                bridge ? new Vector3(bounds.center.x, world.Surface(bounds.center.x, bounds.center.z), bounds.center.z)
                       : root.position;
            int[] layers = objects.Select(r => r.gameObject.layer).ToArray();
            var parts = objects.Select(r => new Surface(r, foot, bridge)).ToArray();
            var camera = new GameObject("Cel rostrum").AddComponent<Camera>();
            camera.enabled = false;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = Color.magenta;
            camera.cullingMask = 1 << Layer;
            camera.orthographic = true;
            camera.orthographicSize = .5f * view.height / ppm;
            camera.aspect = (float)view.width / view.height;
            camera.allowHDR = camera.allowMSAA = false;
            camera.nearClipPlane = .02f;
            camera.farClipPlane = 35;
            int w = view.width * 2, h = view.height * 2;
            var raw = new Texture2D(w * 4, h * 2, TextureFormat.RGBA32, false);
            var surface = new Texture2D(w * 4, h * 2, TextureFormat.RGBA32, false, true);
            var depth = new Texture2D(view.width * 4, view.height * 2, TextureFormat.RGBA32, false, true);
            var read = new Texture2D(w, h, TextureFormat.RGBA32, false);
            var rt = RenderTexture.GetTemporary(w, h, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            var previous = RenderTexture.active;
            try
            {
                foreach (var r in objects)
                    r.gameObject.layer = Layer;
                camera.targetTexture = rt;
                for (int index = 0; index < 8; index++)
                {
                    Quaternion rotation = Quaternion.Euler(43, modelYaw + index * 45, 0);
                    Vector3 center = foot + rotation * new Vector3((view.width * .5f - view.pivotX) / ppm,
                                                                   (view.pivotY - view.height * .5f) / ppm, -16);
                    camera.transform.SetPositionAndRotation(center, rotation);
                    camera.Render();
                    RenderTexture.active = rt;
                    read.ReadPixels(new Rect(0, 0, w, h), 0, 0);
                    read.Apply();
                    var colors = read.GetPixels32();
                    var background = colors[0];
                    var hi = Raster(parts, view, ppm, 2, rotation, pigments);
                    var lo = Raster(parts, view, ppm, 1, rotation, pigments);
                    int overlap = 0, total = 0, filled = 0;
                    for (int i = 0; i < colors.Length; i++)
                    {
                        var c = colors[i];
                        bool covered = Math.Abs(c.r - background.r) + Math.Abs(c.g - background.g) +
                                           Math.Abs(c.b - background.b) >
                                       12;
                        if (!covered)
                            colors[i] = default;
                        else
                        {
                            colors[i].a = 255;
                            filled++;
                        }
                        if (covered || hi[i].a != 0)
                            total++;
                        if (covered && hi[i].a != 0)
                            overlap++;
                    }
                    if (filled == 0 || overlap < total * .97f)
                        throw new InvalidDataException(
                            $"{view.name} {index*45}: colour/depth silhouette mismatch {overlap}/{total}.");
                    int column = index % 4, row = 1 - index / 4;
                    raw.SetPixels32(column * w, row * h, w, h, colors);
                    surface.SetPixels32(column * w, row * h, w, h, hi);
                    depth.SetPixels32(column * view.width, row * view.height, view.width, view.height, lo);
                }
                foreach (var entry in new[] { (raw, "Neutral"), (surface, "Surface"), (depth, "Depth") })
                {
                    entry.Item1.Apply();
                    File.WriteAllBytes(Path.Combine(folder, view.texture + "-" + entry.Item2 + ".png"),
                                       entry.Item1.EncodeToPNG());
                }
                Debug.Log($"FORD_CEL_PLATE {view.texture} pivot {foot.ToString("F4")}.");
            }
            finally
            {
                RenderTexture.active = previous;
                camera.targetTexture = null;
                RenderTexture.ReleaseTemporary(rt);
                for (int i = 0; i < objects.Length; i++)
                    objects[i].gameObject.layer = layers[i];
                foreach (var t in new[] { raw, surface, depth, read })
                    Object.DestroyImmediate(t);
                Object.DestroyImmediate(camera.gameObject);
            }
        }

        sealed class Surface
        {
            public readonly Vector3[] relative;
            public readonly Vector2[] uv;
            public readonly int[] triangles;
            public readonly int[] material;

            public Surface(MeshRenderer renderer, Vector3 foot, bool bridge)
            {
                var mesh = renderer.GetComponent<MeshFilter>().sharedMesh;
                var m = renderer.transform.localToWorldMatrix;
                relative = mesh.vertices.Select(v => m.MultiplyPoint3x4(v) - foot).ToArray();
                uv = mesh.uv;
                triangles = mesh.triangles;
                var inks = new List<Vector4>();
                mesh.GetUVs(1, inks);
                material = bridge ? Enumerable.Repeat(BridgeOak, relative.Length).ToArray()
                                  : inks.Select(v => Mathf.RoundToInt(v.x)).ToArray();
            }
        }

        static Color32[] Raster(Surface[] parts, View view, int ppm, int scale, Quaternion rotation,
                                Color32[] pigments)
        {
            int w = view.width * scale, h = view.height * scale;
            var pixels = new Color32[w * h];
            var depth = new float[w * h];
            Array.Fill(depth, float.PositiveInfinity);
            var inverse = Quaternion.Inverse(rotation);
            foreach (var part in parts)
            {
                var vertices = new Vector3[part.relative.Length];
                for (int i = 0; i < vertices.Length; i++)
                {
                    var p = inverse * part.relative[i];
                    vertices[i] = new Vector3((view.pivotX + p.x * ppm) * scale,
                                              (view.height - view.pivotY + p.y * ppm) * scale, p.z);
                }
                for (int j = 0; j < part.triangles.Length; j += 3)
                {
                    int ia = part.triangles[j], ib = part.triangles[j + 1], ic = part.triangles[j + 2];
                    var a = vertices[ia];
                    var b = vertices[ib];
                    var c = vertices[ic];
                    var u = b - a;
                    var v = c - a;
                    float det = u.x * v.y - u.y * v.x;
                    if (Mathf.Abs(det) < 1e-6f)
                        continue;
                    int left = Mathf.Max(0, Mathf.CeilToInt(Mathf.Min(a.x, b.x, c.x) - .5f));
                    int right = Mathf.Min(w - 1, Mathf.FloorToInt(Mathf.Max(a.x, b.x, c.x) - .5f));
                    int bottom = Mathf.Max(0, Mathf.CeilToInt(Mathf.Min(a.y, b.y, c.y) - .5f));
                    int top = Mathf.Min(h - 1, Mathf.FloorToInt(Mathf.Max(a.y, b.y, c.y) - .5f));
                    int kind = part.material[ia];
                    for (int y = bottom; y <= top; y++)
                        for (int x = left; x <= right; x++)
                        {
                            float dx = x + .5f - a.x, dy = y + .5f - a.y;
                            float s = (dx * v.y - dy * v.x) / det, t = (u.x * dy - u.y * dx) / det;
                            if (s < 0 || t < 0 || s + t > 1)
                                continue;
                            float z = a.z + s * u.z + t * v.z;
                            int at = y * w + x;
                            if (z > depth[at])
                                continue;
                            if (kind == 20)
                            {
                                Vector2 coord = part.uv[ia] * (1 - s - t) + part.uv[ib] * s + part.uv[ic] * t;
                                int tx = 128 * (kind % 8) + Mathf.FloorToInt(Mathf.Repeat(coord.x, 1) * 128);
                                int ty = 128 * (3 - kind / 8) + Mathf.FloorToInt(Mathf.Repeat(coord.y, 1) * 128);
                                if (pigments[ty * 1024 + tx].a < 128)
                                    continue;
                            }
                            depth[at] = z;
                            int d = Mathf.RoundToInt((z + DepthRange) * 65535 / (2 * DepthRange));
                            if (d < 0 || d > 65535)
                                throw new InvalidDataException("Landmark exceeds cel depth range.");
                            pixels[at] = new Color32((byte)(d >> 8), (byte)(d & 255), (byte)kind, 255);
                        }
                }
            }
            return pixels;
        }
    }
}
