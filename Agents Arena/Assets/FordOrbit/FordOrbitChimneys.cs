using UnityEngine;
using UnityEngine.Rendering;

namespace Actor.Presentation.FordOrbit
{
    public sealed class FordOrbitChimneys : MonoBehaviour
    {
        Mesh puffs;
        Material ink;

        public static void Place(FordOrbitWorld world)
        {
            var smoke = new GameObject("Hearth smoke").AddComponent<FordOrbitChimneys>();
            smoke.transform.SetParent(world.Root, false);
            // Both outlets are model anchors: the smoke originates inside the flue at every angle.
            Vector3 inn = new Vector3(-4.84f, world.Surface(-3.8f, 3.9f) + 4.045f, 4.4f);
            Vector3 dyer = new Vector3(5.461f, world.Surface(4.6f, 3.2f) + 3.475f, 3.475f);
            const int wisps = 20;
            var position = new Vector3[wisps * 4];
            var uv = new Vector2[position.Length];
            var clock = new Vector2[position.Length];
            var index = new int[wisps * 6];
            for (int i = 0; i < wisps; i++)
            {
                int start = i * 4;
                for (int j = 0; j < 4; j++)
                {
                    position[start + j] = i < wisps / 2 ? inn : dyer;
                    uv[start + j] = new Vector2(j % 2, j / 2);
                    clock[start + j] = new Vector2(Mathf.Repeat(.137f + (i % 10) * .1f + (i >= 10 ? .048f : 0), 1), i * 2.23f);
                }
                int k = i * 6;
                index[k] = start; index[k + 1] = start + 2; index[k + 2] = start + 1;
                index[k + 3] = start + 2; index[k + 4] = start + 3; index[k + 5] = start + 1;
            }
            smoke.puffs = new Mesh { name = "Hearth trails", vertices = position, uv = uv, uv2 = clock, triangles = index };
            var bounds = new Bounds(inn, Vector3.zero);
            bounds.Encapsulate(dyer);
            bounds.Expand(5);
            smoke.puffs.bounds = bounds;
            smoke.gameObject.AddComponent<MeshFilter>().sharedMesh = smoke.puffs;
            var renderer = smoke.gameObject.AddComponent<MeshRenderer>();
            smoke.ink = new Material(Resources.Load<Shader>("FordOrbit/Smoke"));
            renderer.sharedMaterial = smoke.ink;
            renderer.shadowCastingMode = ShadowCastingMode.Off;
        }

        void OnDestroy()
        {
            if (puffs) Destroy(puffs);
            if (ink) Destroy(ink);
        }
    }
}
