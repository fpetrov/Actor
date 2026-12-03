using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const int SightEdges = 18;
        private const float SightRefresh = .09f;
        private static readonly Color32 SightWash = new(217, 169, 99, 15);
        private static readonly Color32 SightThread = new(235, 197, 129, 112);
        private static readonly Color32 AimWash = new(233, 128, 84, 25);
        private static readonly Color32 AimThread = new(255, 171, 114, 170);

        private sealed class PatrolInk
        {
            public SpriteRenderer figure, bolt;
            public readonly Vector2[] fan = new Vector2[SightEdges + 1];
            public float nextTrace;
            public bool visible;
        }

        private struct WatchStain
        {
            public Vector2 at;
            public float born;
        }

        private readonly Dictionary<int, PatrolInk> patrolInks = new();
        private readonly List<Vector3> watchVertices = new(1600);
        private readonly List<Color32> watchColors = new(1600);
        private readonly List<int> watchTriangles = new(2000);
        private readonly WatchStain[] watchStains = new WatchStain[48];
        private int nextStain;
        private float nextBloodSample;
        private Mesh patrolMesh;
        private Material patrolLineMaterial;
        private MeshRenderer patrolRenderer;

        private void DrawNightWatch(float now)
        {
            if (netHeadlessWorld) return;
            foreach (var painting in patrolInks.Values) painting.visible = false;
            watchVertices.Clear();
            watchColors.Clear();
            watchTriangles.Clear();

            if (patrols.Count > 0 && library.TryGetValue("WatchGuard", out var drawing))
            {
                // Guard figures and the bounded set of sight strips are reused all night.
                float screenHeight = villageCamera.orthographicSize * map.pixelsPerUnit;
                foreach (var guard in patrols)
                {
                    var delta = ToScreen(guard.position - cameraFocus);
                    if (Mathf.Abs(delta.x) > screenHeight * villageCamera.aspect + PatrolSightRange ||
                        Mathf.Abs(delta.y) > screenHeight + PatrolSightRange) continue;
                    if (!patrolInks.TryGetValue(guard.id, out var ink))
                    {
                        ink = new PatrolInk { figure = Place("Дружинник", drawing.still, guard.position, 0, false),
                            bolt = Place("Болт дружины", flightBolt, guard.position, 0, false) };
                        patrolInks.Add(guard.id, ink);
                    }
                    bool hadTrace = ink.figure.enabled;
                    ink.visible = ink.figure.enabled = true;
                    string direction = FacingFire(ToScreen(guard.look));
                    string act = guard.phase switch {
                        PatrolPhase.Aim => "Aim", PatrolPhase.Fire => "Fire", PatrolPhase.Reload => "Reload",
                        _ => guard.moving ? "Walk" : "Idle"
                    };
                    var clip = drawing.Find(act + direction);
                    float age = Mathf.Max(0, now - guard.phaseAt);
                    if (clip != null)
                    {
                        float artTime = guard.phase switch {
                            PatrolPhase.Aim => age * clip.length / PatrolWindup,
                            PatrolPhase.Fire => age * clip.length / PatrolShotDuration,
                            PatrolPhase.Reload => age * clip.length / PatrolReloadSeconds,
                            _ => now + guard.id * .071f
                        };
                        bool cycling = guard.phase == PatrolPhase.Walk || guard.phase == PatrolPhase.Chase;
                        SetDrawing(ink.figure, clip.At(cycling ? artTime : Mathf.Min(artTime, clip.length - .001f)));
                    }
                    PoseFigure(ink.figure, guard.position);

                    var shot = guard.shotPoint - guard.position;
                    ink.bolt.enabled = guard.phase == PatrolPhase.Fire && age < PatrolShotDuration && shot.sqrMagnitude > 1;
                    if (ink.bolt.enabled)
                    {
                        var at = Vector2.Lerp(guard.position, guard.shotPoint, age / PatrolShotDuration);
                        var directionOfBolt = ToScreen(shot);
                        PoseFigure(ink.bolt, at, 13, 1);
                        ink.bolt.transform.localRotation = upright * Quaternion.Euler(0, 0,
                            Mathf.Atan2(-directionOfBolt.y, directionOfBolt.x) * Mathf.Rad2Deg);
                    }
                    if (!hadTrace || now >= ink.nextTrace || ink.nextTrace == 0)
                    {
                        ink.nextTrace = now + SightRefresh;
                        TracePatrolFan(guard, ink);
                    }
                    PaintPatrolFan(guard, ink);
                }
            }
            foreach (var ink in patrolInks.Values)
                if (!ink.visible) ink.figure.enabled = ink.bolt.enabled = false;
            DrawWatchStains(now);
            UploadWatchInk();
        }

        private void TracePatrolFan(PatrolGuard guard, PatrolInk ink)
        {
            var look = guard.look.sqrMagnitude > .01f ? guard.look.normalized : Vector2.up;
            float half = Mathf.Acos(PatrolSightCos);
            for (int i = 0; i <= SightEdges; i++)
            {
                float angle = Mathf.Lerp(-half, half, i / (float)SightEdges);
                float c = Mathf.Cos(angle), s = Mathf.Sin(angle);
                var ray = new Vector2(look.x * c - look.y * s, look.x * s + look.y * c);
                ink.fan[i] = PatrolSightTip(guard, ray) - guard.position;
            }
        }

        private void PaintPatrolFan(PatrolGuard guard, PatrolInk ink)
        {
            bool warning = guard.phase == PatrolPhase.Aim || guard.phase == PatrolPhase.Fire;
            var wash = warning ? AimWash : SightWash;
            var line = warning ? AimThread : SightThread;
            Vector2 origin = guard.position;
            int start = watchVertices.Count;
            WatchVertex(origin, new Color32(wash.r, wash.g, wash.b, 0));
            for (int i = 0; i <= SightEdges; i++) WatchVertex(origin + ink.fan[i], wash);
            for (int i = 1; i <= SightEdges; i++)
            {
                watchTriangles.Add(start);
                watchTriangles.Add(start + i);
                watchTriangles.Add(start + i + 1);
                var left = ink.fan[i - 1];
                var right = ink.fan[i];
                // At an occluding edge, the next ray may terminate across the whole road.
                // Leave a break there so the paint never connects two unrelated ends.
                if (Mathf.Abs(left.magnitude - right.magnitude) <= 21)
                    WatchStroke(origin + left, origin + right, 1.15f, line);
            }
            WatchStroke(origin + ink.fan[0] * .10f, origin + ink.fan[0], .9f, line);
            WatchStroke(origin + ink.fan[SightEdges] * .10f, origin + ink.fan[SightEdges], .9f, line);
        }

        private void DrawWatchStains(float now)
        {
            if (!CouncilActive && now >= nextBloodSample)
            {
                nextBloodSample = now + .36f;
                foreach (var resident in residents)
                {
                    if (!resident.figure.enabled || !pocketOwners.TryGetValue(resident, out var owner) ||
                        !owner.patrolBleeding || (resident.at - cameraFocus).sqrMagnitude > 420 * 420) continue;
                    watchStains[nextStain] = new WatchStain {
                        at = resident.at + new Vector2(((nextStain * 13) % 7 - 3) * .65f, 2),
                        born = now
                    };
                    nextStain = (nextStain + 1) % watchStains.Length;
                }
            }
            foreach (var stain in watchStains)
            {
                float age = now - stain.born;
                if (stain.born <= 0 || age >= 4.5f) continue;
                var color = new Color32(114, 37, 42, (byte)Mathf.RoundToInt(175 * (1 - age / 4.5f)));
                Vector2 point = new(Mathf.Round(stain.at.x), Mathf.Round(stain.at.y));
                WatchStroke(point - Vector2.right, point + Vector2.right, 1.7f, color);
            }
        }

        private void WatchVertex(Vector2 at, Color32 color)
        {
            watchVertices.Add(World(at));
            watchColors.Add(color);
        }

        private void WatchStroke(Vector2 a, Vector2 b, float width, Color32 color)
        {
            var path = b - a;
            if (path.sqrMagnitude < .04f) return;
            var side = new Vector2(-path.y, path.x) * (.5f * width / path.magnitude);
            int p = watchVertices.Count;
            WatchVertex(a + side, color);
            WatchVertex(a - side, color);
            WatchVertex(b - side, color);
            WatchVertex(b + side, color);
            watchTriangles.Add(p); watchTriangles.Add(p + 1); watchTriangles.Add(p + 2);
            watchTriangles.Add(p); watchTriangles.Add(p + 2); watchTriangles.Add(p + 3);
        }

        private void UploadWatchInk()
        {
            if (watchVertices.Count == 0)
            {
                if (patrolRenderer) patrolRenderer.enabled = false;
                return;
            }
            if (!patrolRenderer)
            {
                var shader = Resources.Load<Shader>("FordFlat/PatrolSight");
                if (!shader) return;
                var layer = new GameObject("Очертания дозора");
                layer.transform.SetParent(renderedVillage, false);
                patrolMesh = new Mesh { name = "Линии ночного дозора" };
                patrolMesh.MarkDynamic();
                layer.AddComponent<MeshFilter>().sharedMesh = patrolMesh;
                patrolRenderer = layer.AddComponent<MeshRenderer>();
                patrolRenderer.sortingOrder = -2080;
                patrolRenderer.sharedMaterial = patrolLineMaterial = new Material(shader);
            }
            patrolRenderer.enabled = true;
            patrolMesh.Clear(false);
            patrolMesh.SetVertices(watchVertices);
            patrolMesh.SetColors(watchColors);
            patrolMesh.SetTriangles(watchTriangles, 0);
        }

        private void ReleaseWatchGraphics()
        {
            if (patrolMesh) Destroy(patrolMesh);
            if (patrolLineMaterial) Destroy(patrolLineMaterial);
        }
    }
}
