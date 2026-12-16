using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        [Serializable] public struct LightSource { public int x, y; }

        private const float DefaultDaySeconds = 240, WatchStart = .30f, WatchDawn = .25f, Moonrise = .755f;
        private const float WatchPreparationScale = 1.56f;
        [SerializeField, Min(4)] private float dayLengthSeconds = DefaultDaySeconds;
        private float CycleSeconds => Mathf.Max(4, dayLengthSeconds);
        [SerializeField, Range(0, 1)] private float timeOfDay = 1f / 3f;
        [SerializeField, HideInInspector] private List<Vector2Int> burningTorches = new();
        public Texture2D lightOwners;

        private sealed class Fixture
        {
            public Vector2Int position;
            public SpriteRenderer renderer;
            public Motion flame;
            public Sprite unlit;
            public int source;
            public bool lit;
            public float offset;
        }

        private readonly List<Fixture> lamps = new(), torches = new();
        private readonly List<SpriteRenderer> riverReflections = new();
        private readonly HashSet<Texture> facades = new(), walkSurfaces = new();
        // The indices are encoded as bytes in LightSources.png. Entry zero is unlit.
        private readonly Vector4[] emitters = new Vector4[64];
        private readonly Vector4[] torchLights = new Vector4[16];
#if UNITY_ANDROID
        private readonly Vector4[] mobileTorchLights = new Vector4[16];
        private static readonly float[] MobileWickPower = BuildWickPower();

        private static float[] BuildWickPower()
        {
            var poses = new float[12];
            for (int pose = 0; pose < poses.Length; pose++)
                poses[pose] = Mathf.Sqrt(.96f + .045f * Mathf.Cos((pose - 2) * 1.047198f)
                    + .016f * Mathf.Cos((pose - 3) * .523599f));
            return poses;
        }
#endif
        private readonly Dictionary<Vector2Int, int> sourceIndices = new();
        private int torchCount;
        private bool torchLightsDirty;
        private Fixture nearestTorch;
        private GUIStyle torchPrompt;
        private static readonly int SkyId = Shader.PropertyToID("_FordSky");
        private static readonly int ViewerId = Shader.PropertyToID("_FordViewer");
        private static readonly int TorchLightsId = Shader.PropertyToID("_FordTorches");
        private static readonly int TorchCountId = Shader.PropertyToID("_FordTorchCount");

        private static float Ramp(float low, float high, float value) =>
            Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(low, high, value));

        private void PrepareLighting()
        {
            var sources = map.lightSources;
            if (sources == null || sources.Length >= emitters.Length || !lightOwners)
                throw new InvalidOperationException("Rebuild the Ford light maps and scene.");
            emitters[0] = new Vector4(0, 0, 2, 0);
            for (int i = 0; i < sources.Length; i++)
            {
                var s = sources[i];
                // Different houses and lamplighters begin their evening rounds at different times.
                float threshold = .20f + .55f * ((s.x * 13 + s.y * 31) % 97) / 96f;
                emitters[i + 1] = new Vector4(s.x, s.y, threshold, 0);
                sourceIndices.Add(new Vector2Int(s.x, s.y), i + 1);
            }
            foreach (var name in new[] { "Bakehouse", "HerbCottage", "OilHouse", "Watermill", "Shrine", "FerryHouse", "LampPost" })
                facades.Add(library[name].still.texture);
            walkSurfaces.Add(ground.texture);
            foreach (var name in new[] { "Footbridge", "RepairBridge", "FordStones", "Landing" })
                walkSurfaces.Add(library[name].still.texture);
            Shader.SetGlobalVector("_FordMapSize", new Vector4(map.width, map.height, 0, 0));
            Shader.SetGlobalVectorArray("_FordEmitters", emitters);
            torchLightsDirty = true;
        }

        private bool RegisterFixture(Placement placement, Drawing drawing, SpriteRenderer renderer)
        {
            if (placement.asset == "LanternReflection") riverReflections.Add(renderer);
            bool torch = placement.asset == "OilTorch";
            if (!torch && (placement.asset != "LampPost" || placement.clip != "Lit")) return false;
            var position = new Vector2Int(placement.x, placement.y);
            var fixture = new Fixture {
                position = position, renderer = renderer, flame = drawing.Find("Lit"),
                unlit = drawing.Find("Unlit").frames[0], offset = Mathf.Repeat(placement.x * .17f + placement.y * .13f, 3)
            };
            if (torch)
            {
                fixture.lit = burningTorches.Contains(position);
                torches.Add(fixture);
            }
            else
            {
                fixture.source = sourceIndices[position + new Vector2Int(6, -4)];
                lamps.Add(fixture);
            }
            return true;
        }

        internal Vector2 FlatWindowSources(Vector2 position, float[] footprint)
        {
            // The baked ground map stores a separate lighting threshold for each sill.
            int left = 0, right = 0;
            float leftmost = float.PositiveInfinity, rightmost = float.NegativeInfinity;
            bool Inside(float x, float y) => x >= footprint[0]-4 && x <= footprint[2]+4 && Mathf.Abs(y-footprint[3])<=9;
            for (int i = 0; i < map.lightSources.Length; i++)
            {
                var source = map.lightSources[i];
                if (!Inside(source.x-position.x, source.y-position.y)) continue;
                if (source.x < leftmost) { leftmost=source.x; left=i+1; }
                if (source.x > rightmost) { rightmost=source.x; right=i+1; }
            }
            return new Vector2(left, right);
        }

        private void BindLighting(Material material, Texture sheet)
        {
            material.SetTexture("_FordOwners", lightOwners);
            material.SetFloat("_FordSurface", walkSurfaces.Contains(sheet) ? 1 : facades.Contains(sheet) ? 2 :
                sheet == library["OilTorch"].still.texture ? 3 : sheet == library["RuneCairn"].still.texture ? 4 :
                sheet == library["Glowworm"].still.texture ? 5 : 0);
        }

        private void AdvanceDay(float delta, bool skip)
        {
            if (flatView && WatchRunning && timeOfDay >= WatchDawn && timeOfDay < BellOpens)
            {
                float preparationSeconds = CycleSeconds * WatchPreparationScale;
                float timeSpent = Mathf.Min(delta, (BellOpens - timeOfDay) * preparationSeconds);
                timeOfDay += timeSpent / preparationSeconds;
                delta -= timeSpent;
            }
            timeOfDay = Mathf.Repeat(timeOfDay + delta / CycleSeconds, 1);
            if (skip)
            {
                if (timeOfDay < WatchDawn) timeOfDay = WatchDawn;
                else if (timeOfDay < .50f) timeOfDay = .50f;
                else if (timeOfDay < Moonrise) timeOfDay = Moonrise;
                else if (timeOfDay < .94f) timeOfDay = .94f;
                else timeOfDay = WatchDawn;
            }
        }

        private void UpdateDaylight(float delta, float animationTime, bool skip, bool interact)
        {
            AdvanceDay(delta, skip);
            float sun = -Mathf.Cos(timeOfDay * 2 * Mathf.PI);
            float darkness = 1 - Ramp(-.25f, .23f, sun);
            var night = new Color(.23f, .32f, .56f);
            var horizon = timeOfDay < .5f ? new Color(1.04f, .88f, .98f) : new Color(1.12f, .87f, .82f);
            var daylight = new Color(1.70f, 1.57f, 1.41f);
            var ambient = Color.Lerp(Color.Lerp(night, horizon, Ramp(-.49f, -.045f, sun)), daylight, Ramp(.04f, .55f, sun));

            foreach (var lamp in lamps)
            {
                lamp.lit = darkness > emitters[lamp.source].z;
                SetDrawing(lamp.renderer, lamp.lit ? lamp.flame.At(animationTime + lamp.offset) : lamp.unlit);
            }
            float range = 30 * 30;
            nearestTorch = null;
            foreach (var torch in torches)
            {
                float distance = ((Vector2)torch.position - feet).sqrMagnitude;
                if (distance <= range) { range = distance; nearestTorch = torch; }
            }
            if (interact && nearestTorch != null)
            {
                if (nearestTorch.lit || !WatchRunning || TakeItem(FordItem.Oil, 1))
                    SetTorchLit(nearestTorch, !nearestTorch.lit);
                else ItemNotice("Для огня нужна склянка масла");
            }
            foreach (var torch in torches)
                SetDrawing(torch.renderer, torch.lit ? torch.flame.At(animationTime + torch.offset) : torch.unlit);

            // Large custom maps can have more fires than the local shader table; keep those around this view.
            if (burningTorches.Count > torchLights.Length)
            {
                torches.Sort(CompareTorchDistance);
                torchLightsDirty = true;
            }
            bool lightClearing = councilHearth != null && CouncilFireInView();
            if (lightClearing != councilLightVisible) torchLightsDirty = true;
            councilLightVisible = lightClearing;
            if (torchLightsDirty)
            {
                torchCount = 0;
                foreach (var torch in torches)
                {
                    if (!torch.lit) continue;
                    torchLights[torchCount++] = new Vector4(torch.position.x, torch.position.y - 3, 64, torch.offset);
                    if (torchCount == torchLights.Length) break;
                }
                if (lightClearing)
                {
                    // The permanent hearth shares the village's pixel bands and traveller shadow.
                    int slot = Mathf.Min(torchCount,torchLights.Length-1);
                    torchLights[slot] = new Vector4(councilFireAt.x,councilFireAt.y,120,0);
                    torchCount = slot+1;
                }
            }
            foreach (var reflection in riverReflections)
                reflection.color = new Color(1, 1, 1, darkness);
            Vector4 sky = new(ambient.r, ambient.g, ambient.b, darkness);
            Vector2 shadowAt = feet;
            if (flatView && (WatchSpectating || CouncilClearingOccupied))
            {
                var subject = WatchSpectating ? ObservedSurvivor() : localResident;
                var figure = CouncilClearingOccupied ? CouncilPortraitFigure(subject) : subject?.figure;
                if (figure && figure.enabled)
                {
                    var point = figure.transform.localPosition;
                    shadowAt = new Vector2(point.x, -point.y) * map.pixelsPerUnit;
                }
                else shadowAt = new Vector2(-map.width, -map.height);
            }
            Vector4 observer = new(shadowAt.x, shadowAt.y, animationTime, 0);
            Shader.SetGlobalVector(SkyId, sky);
            Shader.SetGlobalVector(ViewerId, observer);
            #if UNITY_ANDROID
            bool newTorchFrames = torchLightsDirty;
            for (int i = 0; i < torchCount; i++)
            {
                var light = torchLights[i];
                // The light uses the same twelve 100 ms poses as the wick sprite.
                int pose = Mathf.FloorToInt(Mathf.Repeat((animationTime + light.w) / 1.2f, 1f) * MobileWickPower.Length);
                light.w = MobileWickPower[Mathf.Min(pose, MobileWickPower.Length - 1)];
                newTorchFrames |= mobileTorchLights[i].w != light.w;
                mobileTorchLights[i] = light;
            }
            if (newTorchFrames) Shader.SetGlobalVectorArray(TorchLightsId, mobileTorchLights);
            if (torchLightsDirty) Shader.SetGlobalInteger(TorchCountId, torchCount);
            #else
            if (torchLightsDirty)
            {
                Shader.SetGlobalVectorArray(TorchLightsId, torchLights);
                Shader.SetGlobalInteger(TorchCountId, torchCount);
            }
            #endif
            torchLightsDirty = false;
        }

        private void SetTorchLit(Fixture torch, bool lit)
        {
            torch.lit = lit;
            if (!lit) burningTorches.Remove(torch.position);
            else if (!burningTorches.Contains(torch.position)) burningTorches.Add(torch.position);
            torchLightsDirty = true;
        }

        private int CompareTorchDistance(Fixture a, Fixture b) =>
            ((Vector2)a.position - cameraFocus).sqrMagnitude.CompareTo(((Vector2)b.position - cameraFocus).sqrMagnitude);

        private void OnGUI()
        {
            if (flatView) { DrawFlatHud(); return; }
            DrawJourney();
            if (nearestTorch == null || !Application.isPlaying) return;
            torchPrompt ??= new GUIStyle(GUI.skin.box) { alignment = TextAnchor.MiddleCenter, fontSize = 16 };
            string label = nearestTorch.lit ? "F   Потушить факел" : "F   Зажечь факел";
            GUI.Box(new Rect((Screen.width - 194) * .5f, Screen.height - 54, 194, 32), label, torchPrompt);
        }
    }
}
