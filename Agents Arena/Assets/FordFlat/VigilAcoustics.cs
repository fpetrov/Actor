using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    internal enum Voice : byte
    {
        Talk = 1, Whisper, Call, Aside, Council,
        SeenRune, SeenChange, SeenAttack, UnknownBeast,
        MirrorMarked, MirrorClear, MirrorVeiled
    }

    // This is an audibility rule in map pixels. A flight of stairs, the river
    // and a closed wall are all unwalkable but do not block speech in the same way.
    internal sealed class VigilAcoustics
    {
        internal static bool CanTurn(Voice voice) => voice == Voice.Talk || voice == Voice.Call;
        internal static float Range(Voice voice) => voice switch
        {
            Voice.Talk => 144, Voice.Whisper => 48, Voice.Call => 256, Voice.Aside => 26, _ => 0
        };

        internal readonly struct Screen
        {
            public readonly Rect bounds;
            public readonly float cost;
            public Screen(Rect area, float loss) { bounds = area; cost = loss; }
        }

        private readonly struct Edge
        {
            public readonly int index;
            public readonly float length;
            public Edge(int other, float cost) { index = other; length = cost; }
        }

        private const float TurnCost = 14;
        private readonly Rect map;
        private readonly Rect[] walls;
        private readonly Screen[] screens;
        private readonly Vector2[] corners;
        private readonly Edge[][] adjacent;
        private readonly float[] first, reach;
        private Vector2 source;
        private Voice mode;
        private bool prepared;
        internal int WallCount => walls.Length;
        internal int NodeCount => corners.Length;

        internal VigilAcoustics(Rect bounds, Rect[] closed, Screen[] soft)
        {
            map = bounds;
            walls = (Rect[])closed.Clone();
            screens = (Screen[])soft.Clone();
            var nodes = new List<Vector2>();
            foreach (var wall in walls)
            {
                void Add(float x, float y)
                {
                    var p = new Vector2(x, y);
                    if (map.Contains(p) && Clear(p, p)) nodes.Add(p);
                }
                Add(wall.xMin - 1, wall.yMin - 1);
                Add(wall.xMin - 1, wall.yMax + 1);
                Add(wall.xMax + 1, wall.yMin - 1);
                Add(wall.xMax + 1, wall.yMax + 1);
            }
            corners = nodes.ToArray();
            first = new float[corners.Length];
            reach = new float[corners.Length];
            adjacent = new Edge[corners.Length][];
            // Static visibility graph, including both directed edges.
            for (int i = 0; i < corners.Length; ++i)
            {
                var edges = new List<Edge>();
                for (int j = 0; j < corners.Length; ++j)
                {
                    if (j == i) continue;
                    float d = Travel(corners[i], corners[j], Range(Voice.Call) - 2 * TurnCost);
                    if (!float.IsInfinity(d)) edges.Add(new Edge(j, d));
                }
                adjacent[i] = edges.ToArray();
            }
        }

        // Inclusive segment/box clipping. A tangency cannot open a pinhole
        // between two touching walls. No sample spacing can skip a thin wall.
        private static bool Slab(float start, float delta, float min, float max, ref float t0, ref float t1)
        {
            if (delta == 0) return min <= start && start <= max;
            float a = (min - start) / delta, b = (max - start) / delta;
            t0 = Mathf.Max(t0, Mathf.Min(a, b));
            t1 = Mathf.Min(t1, Mathf.Max(a, b));
            return t0 <= t1;
        }

        private static bool Crosses(Rect box, Vector2 start, Vector2 delta)
        {
            float t0 = 0, t1 = 1;
            return Slab(start.x, delta.x, box.xMin, box.xMax, ref t0, ref t1) &&
                   Slab(start.y, delta.y, box.yMin, box.yMax, ref t0, ref t1);
        }

        internal bool Clear(Vector2 a, Vector2 b)
        {
            Vector2 d = b - a;
            foreach (var box in walls)
                if (Crosses(box, a, d)) return false;
            return true;
        }

        private float Travel(Vector2 a, Vector2 b, float limit)
        {
            Vector2 delta = b - a;
            if (limit < 0 || delta.sqrMagnitude > limit * limit || !Clear(a, b))
                return float.PositiveInfinity;
            float length = delta.magnitude;
            foreach (var screen in screens)
            {
                if (!Crosses(screen.bounds, a, delta)) continue;
                length += screen.cost;
                if (length > limit) return float.PositiveInfinity;
            }
            return length;
        }

        private void Prepare(Vector2 origin, Voice voice, float budget)
        {
            source = origin;
            mode = voice;
            prepared = true;
            for (int i = 0; i < corners.Length; ++i)
                first[i] = reach[i] = Travel(origin, corners[i], budget - TurnCost) + TurnCost;
            // Exactly one relaxation from the immutable first hop. No
            // arbitrarily long paths or repeated per-listener graph searches.
            for (int i = 0; i < corners.Length; ++i)
            {
                if (first[i] + TurnCost > budget) continue;
                foreach (var e in adjacent[i])
                    reach[e.index] = Mathf.Min(reach[e.index], first[i] + e.length + TurnCost);
            }
        }

        internal bool Hears(Vector2 origin, Vector2 listener, Voice voice)
        {
            float budget = Range(voice);
            if (budget <= 0 || !map.Contains(origin) || !map.Contains(listener) ||
                (origin - listener).sqrMagnitude > budget * budget) return false;
            if (Travel(origin, listener, budget) <= budget) return true;
            if (!CanTurn(voice)) return false;
            if (!prepared || !origin.Equals(source) || voice != mode) Prepare(origin, voice, budget);
            for (int i = 0; i < corners.Length; ++i)
            {
                if (reach[i] > budget) continue;
                if (Travel(corners[i], listener, budget - reach[i]) <= budget - reach[i]) return true;
            }
            return false;
        }
    }

    public sealed partial class FordVillage
    {
        private VigilAcoustics acoustics;
        private VigilAcoustics Hearing => acoustics ??= BuildAcoustics();

        private VigilAcoustics BuildAcoustics()
        {
            // Headless rooms skip painting, so read only the two JSON catalogs.
            // Their rectangles are also used by art/village/geometry.py --flat.
            var footprints = FordFlatVillage.GroundBounds();
            var walls = new List<Rect>();
            var screens = new List<VigilAcoustics.Screen>();
            foreach (var obj in map.objects)
            {
                if (!footprints.TryGetValue(obj.asset, out var f)) continue;
                float l = obj.flip ? -f.xMax : f.xMin, r = obj.flip ? -f.xMin : f.xMax;
                var area = Rect.MinMaxRect(obj.x + l, obj.y + 1 + f.yMin, obj.x + r, obj.y + 1 + f.yMax);
                switch (obj.asset)
                {
                    case "Belfry": case "Shrine": case "Fence":
                        screens.Add(new VigilAcoustics.Screen(area, 10)); break;
                    case "Woodpile": case "Boulder": case "Cart": case "Well":
                        screens.Add(new VigilAcoustics.Screen(area, 6)); break;
                    case "Footbridge": case "RepairBridge": case "LampPost": case "GraveMarker":
                    case "BarleySheaf": case "Supplies": case "FallenTrunk": case "Sawhorse": case "Rowboat":
                        break;
                    default: walls.Add(area); break;
                }
            }
            var stall = footprints["WitchStall"];
            stall.position += WitchStallAt;
            screens.Add(new VigilAcoustics.Screen(stall, 12));
            return new VigilAcoustics(new Rect(0, 0, map.width, map.height), walls.ToArray(), screens.ToArray());
        }
    }
}
