using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace Actor.Presentation.FordOrbit
{
    // Paint can extend past the model, e.g. hanging hops or the tassels of an awning.
    // Register these pixels to the depth of their nearest attachment in the same drawing.
    public sealed class FordOrbitCelTrim : MonoBehaviour
    {
        Mesh mesh;

        public static GameObject Add(Transform site, Vector3 foot, Material ink, int width, int height, float pivotX,
                                     float pivotY, float ppm)
        {
            var color = (Texture2D)ink.mainTexture;
            var surface = (Texture2D)ink.GetTexture("_ViewDepth");
            var paint = color.GetPixels32();
            var reference = surface.GetPixels32();
            var vertices = new List<Vector3>();
            var normals = new List<Vector3>();
            var coords = new List<Vector2>();
            var codes = new List<Vector4>();
            var triangles = new List<int>();
            int[] closest = new int[width * height], queue = new int[width * height];
            for (int frame = 0; frame < 8; frame++)
            {
                int ox = frame % 4 * width, oy = (1 - frame / 4) * height;
                int Atlas(int pos) => ox + pos % width + (oy + pos / width) * surface.width;
                int head = 0, tail = 0, extra = 0;
                for (int p = 0; p < closest.Length; p++)
                {
                    int at = Atlas(p);
                    closest[p] = -1;
                    if (reference[at].a >= 128)
                    {
                        closest[p] = p;
                        queue[tail++] = p;
                    }
                    else if (paint[at].a >= 128)
                        extra++;
                }
                if (extra == 0 || tail == 0)
                    continue;
                while (head < tail)
                {
                    int p = queue[head++], x = p % width;
                    void Visit(int n)
                    {
                        if (closest[n] >= 0)
                            return;
                        closest[n] = closest[p];
                        queue[tail++] = n;
                    }
                    if (x > 0)
                        Visit(p - 1);
                    if (x + 1 < width)
                        Visit(p + 1);
                    if (p >= width)
                        Visit(p - width);
                    if (p + width < closest.Length)
                        Visit(p + width);
                }
                Quaternion rotation = Quaternion.Euler(43, frame * 45, 0);
                Vector3 normal = site.InverseTransformDirection(rotation * Vector3.back);
                for (int p = 0; p < closest.Length; p++)
                {
                    int at = Atlas(p);
                    if (reference[at].a >= 128 || paint[at].a < 128)
                        continue;
                    var attach = reference[Atlas(closest[p])];
                    float z = (attach.r * 256 + attach.g) * (24f / 65535f) - 12;
                    int x = p % width, y = p / width, index = vertices.Count;
                    Vector3 Corner(int u, int v) => site.InverseTransformPoint(
                        foot + rotation * new Vector3((x + u - pivotX) / ppm, (y + v - (height - pivotY)) / ppm, z));
                    vertices.Add(Corner(0, 0));
                    vertices.Add(Corner(1, 0));
                    vertices.Add(Corner(1, 1));
                    vertices.Add(Corner(0, 1));
                    Vector2 uv = new Vector2((ox + x + .5f) / surface.width, (oy + y + .5f) / surface.height);
                    for (int j = 0; j < 4; j++)
                    {
                        coords.Add(uv);
                        normals.Add(normal);
                        codes.Add(new Vector4(attach.b, 0, 0, 100 + frame));
                    }
                    triangles.Add(index);
                    triangles.Add(index + 2);
                    triangles.Add(index + 1);
                    triangles.Add(index);
                    triangles.Add(index + 3);
                    triangles.Add(index + 2);
                }
            }
            if (vertices.Count == 0)
                return null;
            var obj = new GameObject("Paint beyond the silhouette");
            obj.transform.SetParent(site, false);
            var trim = obj.AddComponent<FordOrbitCelTrim>();
            trim.mesh = new Mesh { name = site.name + " – painted silhouette" };
            if (vertices.Count > 65535)
                trim.mesh.indexFormat = IndexFormat.UInt32;
            trim.mesh.SetVertices(vertices);
            trim.mesh.SetNormals(normals);
            trim.mesh.SetUVs(0, coords);
            trim.mesh.SetUVs(1, codes);
            trim.mesh.SetTriangles(triangles, 0);
            obj.AddComponent<MeshFilter>().sharedMesh = trim.mesh;
            var renderer = obj.AddComponent<MeshRenderer>();
            renderer.sharedMaterial = ink;
            renderer.shadowCastingMode = ShadowCastingMode.Off;
            renderer.receiveShadows = false;
            return obj;
        }

        void OnDestroy()
        {
            if (mesh)
                Destroy(mesh);
        }
    }
}
