using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage : MonoBehaviour
    {
        [Serializable]
        public sealed class Motion
        {
            public string name;
            public float length;
            public float[] times;
            public Sprite[] frames;

            public Sprite At(float time)
            {
                float phase = Mathf.Repeat(time, length);
                for (int i = times.Length - 1; i > 0; i--)
                    if (phase >= times[i]) return frames[i];
                return frames[0];
            }
        }

        [Serializable]
        public sealed class Drawing
        {
            public string name;
            public Sprite still;
            public Motion[] motions;
            private Dictionary<string, Motion> byName;
            public Motion Find(string key)
            {
                if (byName == null)
                {
                    byName = new Dictionary<string, Motion>();
                    foreach (var motion in motions) byName.Add(motion.name, motion);
                }
                return byName.TryGetValue(key, out var result) ? result : null;
            }
        }

        [Serializable] public sealed class Placement { public string asset, clip; public int x, y; public bool flip; }
        [Serializable] public sealed class Layout { public int width, height, pixelsPerUnit, spawnX, spawnY; public Placement[] objects; public LightSource[] lightSources; }

        public TextAsset layout;
        public Sprite ground, lanternLight;
        public Texture2D paths;
        public Camera villageCamera;
        public Drawing[] drawings;
        public Material pixelMaterial;
        private readonly Dictionary<Texture, Material> materials = new();
        private FordFlatVillage flatView;

        private sealed class Moving
        {
            public SpriteRenderer renderer;
            public Motion loop, east, west;
            public Sprite calm;
            public Vector2 pixel;
            public float phase, lag, brushRadius;
            public float bend, bendVelocity, contactDirection, height;
            public bool woody, windOnly;
            public float contactBelow;
#if UNITY_ANDROID && !UNITY_EDITOR
            [System.NonSerialized] public float visibilityRadius;
#endif
        }

        private readonly List<Moving> moving = new();
        private MaterialPropertyBlock bendProperties;
        private static readonly int BendId = Shader.PropertyToID("_FordBend");
        private float lastSceneryTime;
        private readonly Dictionary<string, Drawing> library = new();
        private static readonly string[] Professions = { "Lamplighter", "Baker", "Herbalist", "Miller", "BellKeeper", "Carpenter", "Wolf" };
        private Layout map;
        [SerializeField, HideInInspector] private Transform renderedVillage;
        private SpriteRenderer player;
        private Vector2 feet, previousFeet, cameraFocus, cameraVelocity, lead, leadVelocity;
        private readonly System.Random weather = new();
        private readonly List<Gust> gusts = new(3);
        private float nextGust, gaitTime, idleTime;

        private struct Gust
        {
            public float start, speed, slant, pace, lifetime;
            public bool east;
        }
        private int profession;
        private string heading = "South";
        private Motion action;
        private float actionStart;

        private void OnEnable()
        {
            // Unity can reload managed assemblies during Play. Rebuild the lookup tables and their renderers together.
            if (Application.isPlaying && renderedVillage && library.Count == 0)
            {
                var oldMaterials = new HashSet<Material>();
                foreach (var child in renderedVillage.GetComponentsInChildren<SpriteRenderer>(true))
                    if (child.sharedMaterial && child.sharedMaterial.hideFlags == HideFlags.DontSave) oldMaterials.Add(child.sharedMaterial);
                foreach (var old in oldMaterials) Destroy(old);
                renderedVillage.gameObject.SetActive(false);
                Destroy(renderedVillage.gameObject);
                CreateVillage(feet);
            }
        }

        private void Start()
        {
            if (library.Count == 0) CreateVillage(null);
            if (flatView)
            {
                FordNetSession.EnsureFor(gameObject.scene);
                ConfigureVigilControl();
            }
#if UNITY_ANDROID && !UNITY_EDITOR
            if (flatView && !netHeadlessWorld)
            {
                EnableMobileTouch();
                BeginMobileResolution();
                StartCoroutine(CheckMobileWorldRendering());
            }
#endif
        }

        private bool netHeadlessWorld;

        private void CreateVillage(Vector2? resumeAt)
        {
            renderedVillage = new GameObject("Village drawings").transform;
            renderedVillage.SetParent(transform, false);
            map = JsonUtility.FromJson<Layout>(layout.text);
            nextGust = Between(1, 3);
            foreach (var drawing in drawings) library.Add(drawing.name, drawing);
            bendProperties = new MaterialPropertyBlock();
            flatView = GetComponent<FordFlatVillage>();
            netHeadlessWorld = flatView && Array.IndexOf(Environment.GetCommandLineArgs(),"--ford-server") >= 0;
            if (flatView) LoadExtensionDrawings();
            // The room uses the same passage, fixtures and actor logic. Directional atlases and
            // static scene dressing are client assets and would otherwise be resident once per lobby.
            if (flatView) { if (!netHeadlessWorld) flatView.Prepare(library.Values.Distinct().ToArray(), map.pixelsPerUnit); }
            else PrepareGeometry();
            PrepareCover();
            PrepareLighting();
            var centre = new Vector2(map.width, map.height) * .5f;
            Place("River valley", ground, centre, -5000);
            foreach (var entry in map.objects)
            {
                if (netHeadlessWorld && Array.IndexOf(Professions,entry.asset)<0 &&
                    entry.asset is not ("OilTorch" or "RepairBridge" or "Belfry")) continue;
                var drawing = library[entry.asset];
                Vector2 pixel = new(entry.x, entry.y + 1);
                int depth = entry.y;
                switch (entry.asset)
                {
                    case "RiverGlints": case "RiverFoam": case "LanternReflection": depth -= 3000; break;
                    case "Footbridge": case "RepairBridge": case "FordStones": depth -= 2200; break;
                }

                if (entry.asset == "KitchenGarden") { PlantGarden(pixel, depth, entry.flip); continue; }
                var clip = drawing.Find(entry.clip);
                var structure = flatView && flatView.HasGarden(entry.asset) ? null : drawing.Find("Structure");
                var renderer = Place(entry.asset, structure?.frames[0] ?? clip?.frames[0] ?? drawing.still, pixel, depth);
                renderer.flipX = entry.flip;
                if (solids.TryGetValue(entry.asset,out var solid)) AttachGeometry(renderer,solid,entry.flip);
                if (structure != null)
                {
                    facadeRoot = pixel + Vector2.down*4;
                    PlantFacade(entry.asset, pixel, depth, entry.flip);
                    facadeRoot = null;
                }
                if (Array.IndexOf(Professions, entry.asset) >= 0) { AddResident(drawing, renderer, clip, pixel); continue; }
                if (RegisterFixture(entry, drawing, renderer)) continue;
                if (entry.clip == "Wind" || entry.asset == "Herbs")
                {
                    bool flexible = entry.asset is "MeadowGrass" or "SilverGrass" or "Sedge" or "Reeds" or "Herbs";
                    bool bush = entry.asset == "Briar";
                    if (flexible || bush)
                    {
                        // Feet can pass between the rear stalks and the low fringe on the near edge.
                        var stalks = standingScenery[standingScenery.Count-1];
                        stalks.bias -= bush ? 5 : 7;
                        standingScenery[standingScenery.Count-1] = stalks;
                        PoseScenery(stalks);
                        var front = Place("Near leaves", library["GrassFringe"].Find(entry.asset).frames[0],
                            pixel + Vector2.up * 3, depth + 4, inkRoot: flatView ? pixel : null);
                        front.flipX = entry.flip;
                    }
                    moving.Add(new Moving {
                        renderer = renderer, pixel = pixel, calm = drawing.Find("Calm").frames[0],
                        east = drawing.Find(entry.flip ? "GustWest" : "GustEast"),
                        west = drawing.Find(entry.flip ? "GustEast" : "GustWest"),
                        brushRadius = flexible || bush ? Mathf.Clamp(drawing.still.rect.width * .47f, 6, 19) : 0,
                        height = drawing.still.rect.height, woody = bush,
                        lag = (flexible ? 0 : .26f) + .16f * Mathf.PerlinNoise(pixel.x * .04f, pixel.y * .04f)
                    });
                }
                else if (clip != null && clip.frames.Length > 1)
                {
                    moving.Add(new Moving {
                        renderer = renderer, pixel = pixel, loop = clip,
                        phase = Mathf.PerlinNoise(pixel.x * .013f, pixel.y * .013f) * 3
                    });
                }
            }

            feet = resumeAt ?? (flatView ? flatView.StartAt : new Vector2(map.spawnX, map.spawnY));
            player = Place("Traveller", library[Professions[0]].still, feet, (int)feet.y);
            localResident = AddResident(library[Professions[0]], player, null, feet);
            CreateNightSky(centre);
            PrepareWilds();
            PrepareAltars();
            if (flatView)
            {
                PrepareSatchel();
                PrepareVillageMarket();
                PrepareCrafts();
                PrepareVillageJobs();
                PrepareMonsterRoosts();
                PrepareCouncilWorld();
                ResumeWatch();
            }
            UpdateView(0, null);
            if (flatView) flatView.Pose(viewCos, viewSin, upright);
            previousFeet = cameraFocus = feet;
            UpdateCamera(0f);
#if UNITY_ANDROID && !UNITY_EDITOR
            if (flatView && !netHeadlessWorld) PrepareMobileScenery();
#endif
            UpdateDaylight(0, 0, false, false);
            UpdateNightSky(0, 0, false);
            UpdateMarketWorld(0, 0);
            TrackTravellerInk();
        }

        private SpriteRenderer Place(string title, Sprite sprite, Vector2 pixel, int order, bool scenery = true, Vector2? inkRoot = null)
        {
            var obj = new GameObject(title);
            obj.transform.SetParent(renderedVillage, false);
            obj.transform.localPosition = World(pixel);
            var renderer = obj.AddComponent<SpriteRenderer>();
            SetDrawing(renderer, sprite);
            renderer.sortingOrder = order;
            if (scenery) RegisterScenery(renderer, pixel, order, inkRoot);
            return renderer;
        }

        internal void SetFlatRail(SpriteRenderer renderer, Sprite sprite) => SetDrawing(renderer, sprite);

        private void SetDrawing(SpriteRenderer renderer, Sprite sprite)
        {
            if (netHeadlessWorld)
            {
                renderer.sprite=sprite;
                if (renderer.sharedMaterial!=pixelMaterial) renderer.sharedMaterial=pixelMaterial;
                return;
            }
            if (flatView) sprite = flatView.Resolve(renderer, sprite);
            if (renderer.sprite == sprite) return;
            renderer.sprite = sprite;
            if (!materials.TryGetValue(sprite.texture, out var material))
            {
                material = new Material(pixelMaterial) { mainTexture = sprite.texture, hideFlags = HideFlags.DontSave };
                material.SetTexture("_FordJoinery",joinery);
                material.SetTexture("_FordLight", lanternLight.texture);
                material.SetVector("_WorldToLight", new Vector4(map.pixelsPerUnit / (float)map.width,
                    map.pixelsPerUnit / (float)map.height, 0, 1));
                material.SetFloat("_LightResponse", sprite.texture == ground.texture ? 1f : .21f);
                BindLighting(material, sprite.texture);
                material.SetFloat("_FordSolidCover", solidSheets.Contains(sprite.texture) ? 1f : 0f);
                if (flatView) flatView.Configure(material, sprite.texture, solidSheets, walkSurfaces, facades, library);
#if UNITY_ANDROID || UNITY_EDITOR
                if (mobileBackupShader) material.shader = mobileBackupShader;
#endif
                materials.Add(sprite.texture, material);
            }
            if (renderer.sharedMaterial != material) renderer.sharedMaterial = material;
            if (flatView) flatView.BindBillboard(renderer);
            if (reliefDrawings.TryGetValue(renderer,out var ink)) SyncGeometry(renderer,ink);
        }

        private void OnDestroy()
        {
            StopVigilControl();
#if UNITY_ANDROID || UNITY_EDITOR
            DisableMobileTouch();
            DisposeMobileResolution();
#endif
            if (net) NetForget();
            if (flatView) ReleaseExtensionDrawings();
            if (flatView) { ReleaseWatchGraphics(); DisposeCrafts(); ReleaseHearthInks(); ReleaseCouncilWorld(); }
            foreach (var mesh in solids.Values)
                if (Application.isPlaying) Destroy(mesh); else DestroyImmediate(mesh);
            if (skyMaterial)
            {
                if (Application.isPlaying) Destroy(skyMaterial); else DestroyImmediate(skyMaterial);
            }
            foreach (var material in materials.Values)
            {
                if (Application.isPlaying) Destroy(material);
                else DestroyImmediate(material);
            }
        }

        private Vector3 World(Vector2 pixel) => new(pixel.x / map.pixelsPerUnit, -pixel.y / map.pixelsPerUnit, 0);

        private float Between(float low, float high) => low + (float)weather.NextDouble() * (high - low);

        private void AdvanceWeather(float time)
        {
            for (int i = gusts.Count - 1; i >= 0; i--)
                if (time > gusts[i].start + gusts[i].lifetime) gusts.RemoveAt(i);
            while (time >= nextGust)
            {
                float speed = Between(190, 335), slant = Between(-.30f, .30f);
                float lifetime = (map.width + Mathf.Abs(slant) * map.height) / speed + 2.5f;
                if (time <= nextGust + lifetime)
                    gusts.Add(new Gust { start = nextGust, speed = speed, slant = slant, lifetime = lifetime,
                        pace = Between(.82f, 1.24f), east = weather.Next(2) == 0 });
                nextGust += Between(8, 22);
            }
        }

        private float GustAge(Moving plant, Gust gust, float time)
        {
            float dx = gust.east ? plant.pixel.x : map.width - plant.pixel.x;
            float dy = gust.slant >= 0 ? plant.pixel.y : map.height - plant.pixel.y;
            return (time - gust.start - (dx + dy * Mathf.Abs(gust.slant)) / gust.speed - plant.lag) * gust.pace;
        }

        private Sprite Wind(Moving plant, float time)
        {
            for (int i = gusts.Count - 1; i >= 0; i--)
            {
                var gust = gusts[i];
                float age = GustAge(plant, gust, time);
                var clip = gust.east ? plant.east : plant.west;
                if (age >= 0 && age < clip.length) return clip.At(age);
            }
            return plant.calm;
        }

        private void BendLeaves(Moving plant, float time, float dt)
        {
            float wind = 0;
            float duration = plant.woody ? 1.55f : 1.40f;
            for (int i = gusts.Count - 1; i >= 0; i--)
            {
                var gust = gusts[i];
                float phase = GustAge(plant, gust, time) / duration;
                if (phase < 0 || phase >= 1) continue;
                float wave = Mathf.Sin(Mathf.PI * phase);
                wind += (gust.east ? 1 : -1) * wave * wave * (plant.woody ? 3.8f : 3.3f);
            }

            Vector2 offset = feet - (plant.pixel + Vector2.up * (plant.contactBelow - 4));
            float dx = offset.x / (plant.brushRadius + 3);
            float dy = offset.y / (plant.brushRadius * .58f + 3);
            float contact = 1 - Mathf.SmoothStep(0, 1, Mathf.Clamp01(dx * dx + dy * dy));
            Vector2 step = ToScreen(feet - previousFeet);
            if (contact <= .001f) plant.contactDirection = 0;
            else if (step.sqrMagnitude > .0001f)
                plant.contactDirection = Mathf.Abs(step.x) > .04f ? Mathf.Sign(step.x)
                    : Mathf.Abs(ToScreen(offset).x) > .5f ? -Mathf.Sign(ToScreen(offset).x) : Mathf.Sign(step.y);
            wind += WeatherBend(plant.pixel, time);
            float push = plant.windOnly ? 0 : plant.contactDirection * contact * (plant.woody ? 6.5f : 4f);
            float limit = plant.woody ? 7.5f : Mathf.Min(5f, plant.height * .36f);
            float target = Mathf.Clamp(wind + push, -limit, limit);
            float previous = plant.bend;
            plant.bend = Mathf.SmoothDamp(previous, target, ref plant.bendVelocity,
                plant.woody ? .15f : .11f, Mathf.Infinity, dt);
            if (Mathf.Abs(plant.bend) + Mathf.Abs(target) < .008f) plant.bend = plant.bendVelocity = 0;
            if (previous == plant.bend) return;
            float hinge = plant.windOnly ? plant.pixel.y - plant.height : plant.pixel.y - 2;
            bendProperties.SetVector(BendId, new Vector4(plant.bend, hinge - plant.pixel.y,
                (plant.windOnly ? -1f : 1f) / plant.height, 1f / map.pixelsPerUnit));
            plant.renderer.SetPropertyBlock(bendProperties);
        }

        private void Update()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            UpdateMobileResolution();
#endif
#if UNITY_ANDROID || UNITY_EDITOR
            if (mobileTouch!=null) PollMobileControls();
#endif
            float time = Time.timeSinceLevelLoad;
            var keys = Keyboard.current;
            float dt = Time.deltaTime;
            if (flatView && OnlineFrame(time,dt)) return;
            if (flatView)
            {
                UpdateFlatHudInput();
                bool atCouncil = CouncilActive;
                ConsiderPatrolNight(time);
                StepCouncil(dt);
                if (atCouncil && !CouncilActive) return; // Keep the last ballot input out of the first hunting frame.
                if (CouncilActive)
                {
                    UpdateView(dt, CouncilTyping ? null : keys);
                    PoseSuspendedVillage();
                    flatView.Pose(viewCos, viewSin, upright);
                    if (BellCutscene)
                    {
                        previousFeet = feet;
                        UpdateCamera(dt);
                    }
                    DrawBelfry(time);
                    // The night sky, flame and camera keep moving while play and the village clock are suspended.
                    UpdateDaylight(0, time, false, false);
                    UpdateNightSky(dt, time, false);
                    AnimateScenery(time);
                    UpdateWildLights(time);
                    UpdateCouncilWorld(time);
                    UpdateMarketWorld(time, dt);
                    TrackTravellerInk();
                    return;
                }
                if (!HudConsumesInput) UpdateTablePlayers(keys);
                UpdateCrafts(time, dt, !HudConsumesInput && ResidentCanAct(localResident) && !WatchFinished ? keys : null);
            }
            bool worldInput = !flatView || !CraftConsumesInput && !CraftOpen && !HudConsumesInput && !WatchFinished;
            UpdateView(dt, worldInput ? keys : null);
            if (flatView)
            {
                AdvanceBatFlights(time);
                var actions=worldInput && ResidentCanAct(localResident) ? keys : null;
                HandleVillageJobInput(actions);
                HandleMonsterInput(actions);
            }
            float oldClock = timeOfDay;
            UpdateDaylight(dt, time, worldInput && !WatchRunning && keys?.nKey.wasPressedThisFrame == true,
                worldInput && (!flatView || ResidentCanAct(localResident)) && keys?.fKey.wasPressedThisFrame == true);
            bool crossedDawn = oldClock < WatchDawn && timeOfDay >= WatchDawn;
            bool skippedToNextDay = timeOfDay < oldClock && (timeOfDay >= WatchDawn || oldClock < WatchDawn);
            if (crossedDawn || skippedToNextDay)
            {
                if (flatView) ResolveWatchDawn();
                NewRuneDay(time);
                if (flatView) ClearCompanionRunes();
            }
            previousFeet = feet;
            MoveTraveller(time, worldInput && (!flatView || ResidentCanAct(localResident)) ? keys : null);
            if (flatView) StepOtherTravellers(time, dt, worldInput ? keys : null);
            if (flatView)
            {
                flatView.Pose(viewCos, viewSin, upright);
                flatView.Zoom(villageCamera, worldInput ? (Mouse.current?.scroll.ReadValue().y ?? 0) : 0, dt);
            }
            UpdateCamera(dt);
            AnimateScenery(time);
            UpdateNightSky(dt, time, worldInput && !WatchRunning && keys?.pKey.wasPressedThisFrame == true);
            UpdateAltars(time);
            UpdateWildlife(time, dt);
            UpdateWildLights(time);
            UpdateResidents(time, dt);
            if (flatView)
            {
                StepPatrols(time,dt);
                DrawNightWatch(time);
                UpdateSatchel(time, dt, worldInput && !WatchFinished);
                CheckWatchVictory();
                MarkActiveTraveller(time);
                foreach (var person in residents) DrawBatTravel(person,time);
                UpdateCouncilWorld(time);
            }
            UpdateMarketDay();
            UpdateMarketWorld(time, dt);
            TrackTravellerInk();
        }

        // Actors and loose objects retain their map positions while time is held at the council.
        // Their billboards still need the new camera basis each time a player turns Q/E.
        private void PoseSuspendedVillage()
        {
            foreach (var resident in residents)
            {
                if (!resident.figure.enabled) continue;
                PoseFigure(resident.figure,resident.at);
                DrawItemInHand(resident);
                resident.breath.enabled=false;
            }
            foreach (var item in looseItems)
                PoseFigure(item.ink,item.at,4+.5f*Mathf.Sin(councilBeganAt*2+item.at.x*.1f));
            foreach (var animal in fauna)
                PoseFigure(animal.ink,animal.at,animal.lift,animal.species==Species.Bird && animal.lift>10 ? 160 : 0);
            foreach (var print in hearthPrints) PoseFootprint(print);
            foreach (var trap in watchSnares) PoseFigure(trap.ink,trap.at,0,-2);
            foreach (var dust in dustCircles) PoseFigure(dust.ink,dust.at,0,-3);
            foreach (var bolt in watchBolts) PoseFlyingBolt(bolt,(councilBeganAt-bolt.fired)/bolt.duration);
            UpdateAltars(councilBeganAt);
            if (targetSeal) targetSeal.enabled=false;
            if (travellerBadge) travellerBadge.enabled=false;
        }

        private void AnimateScenery(float time)
        {
            float dt = Mathf.Clamp(time - lastSceneryTime, 0, .10f);
            lastSceneryTime = time;
            AdvanceWeather(time);
#if UNITY_ANDROID && !UNITY_EDITOR
            if (flatView && !netHeadlessWorld)
            {
                RefreshMobileScenery();
                foreach (var item in visibleMobileScenery) AnimateSceneryItem(item, time, dt);
                return;
            }
#endif
            float yRange = villageCamera.orthographicSize * Mathf.Max(1, villageCamera.aspect) * map.pixelsPerUnit + 155;
            float xRange = villageCamera.orthographicSize * Mathf.Max(1, villageCamera.aspect) * map.pixelsPerUnit + 160;
            Vector3 cameraPosition = villageCamera.transform.position;
            Vector2 centre = new(cameraPosition.x * map.pixelsPerUnit, -cameraPosition.y * map.pixelsPerUnit);
            foreach (var item in moving)
            {
                if (Mathf.Abs(item.pixel.x - centre.x) > xRange || Mathf.Abs(item.pixel.y - centre.y) > yRange) continue;
                AnimateSceneryItem(item, time, dt);
            }
        }

        private void AnimateSceneryItem(Moving item, float time, float dt)
        {
            if (item.brushRadius > 0) { BendLeaves(item, time, dt); return; }
            var sprite = item.loop == null ? Wind(item, time) : item.loop.At(time + item.phase);
            if (item.renderer.sprite != sprite) SetDrawing(item.renderer, sprite);
        }

        private bool CanStand(Vector2 pixel)
        {
            int x = Mathf.RoundToInt(pixel.x), y = map.height - 1 - Mathf.RoundToInt(pixel.y);
            if (x < 4 || y < 4 || x >= map.width - 4 || y >= map.height - 4) return false;
            return !(flatView && (CraftBridgeGap(pixel) || CouncilWorldBlocks(pixel) || MarketBlocks(pixel))) && !AltarBlocks(pixel) && paths.GetPixel(x - 3, y).r > .5f && paths.GetPixel(x + 3, y).r > .5f &&
                   paths.GetPixel(x, y - 3).r > .5f && paths.GetPixel(x, y + 3).r > .5f;
        }

        private bool InteractPressed(Keyboard keys) => flatView ? keys.spaceKey.wasPressedThisFrame : keys.eKey.wasPressedThisFrame;

        private void MoveTraveller(float time, Keyboard keys)
        {
            var direction = Vector2.zero;
            if (keys != null)
            {
                if (keys.tabKey.wasPressedThisFrame && morph == 0 && !wolfForm && !WatchRunning) { profession = (profession + 1) % (Professions.Length - 1); action = null; }
                if (keys.aKey.isPressed || keys.leftArrowKey.isPressed) direction.x--;
                if (keys.dKey.isPressed || keys.rightArrowKey.isPressed) direction.x++;
                if (keys.wKey.isPressed || keys.upArrowKey.isPressed) direction.y--;
                if (keys.sKey.isPressed || keys.downArrowKey.isPressed) direction.y++;
            }

#if UNITY_ANDROID || UNITY_EDITOR
            if (keys!=null && mobileTouch!=null && mobileTouch.Stick!=Vector2.zero) direction=mobileTouch.Stick;
#endif
            PollRunes(time, keys);
            if (AdvanceMorph()) return;
            player.flipX = false;
            var drawing = CurrentBody;
            bool wolf = wolfForm;
            bool rescue = keys?.rKey.wasPressedThisFrame == true && (!flatView || TryRescueNearby());
            if (keys != null && (InteractPressed(keys) && !usedAltar || rescue))
            {
                string cue = rescue ? (wolf ? "Idle" + heading : "Rescue") : wolf ? "Lunge" + heading : "Work";
                action = drawing.Find(cue);
                actionStart = time;
                if (flatView && wolf && InteractPressed(keys)) WolfStrikeResident();
            }
            bool walking = direction != Vector2.zero;
            if (walking)
            {
                action = null;
                worldHeading = FromScreen(direction.normalized);
                Vector2 delta = worldHeading * (Mathf.Clamp01(direction.magnitude) * WalkSpeed * Mathf.Min(Time.deltaTime, .1f));
                feet = WalkOnPaths(feet, delta);
            }
            heading = FacingFire(ToScreen(worldHeading));
            if (action != null && time - actionStart >= action.length) action = null;
            float travelled = (feet - previousFeet).magnitude;
            walking = travelled > .001f;
            if (walking) { gaitTime += travelled / (wolf ? 94f : 78f); idleTime = 0; }
            else { idleTime += Time.deltaTime; gaitTime = 0; }
            string gait = walking ? (wolf ? "Run" : "Walk") : "Idle";
            SetDrawing(player, action != null ? action.At(time - actionStart) : drawing.Find(gait + heading).At(walking ? gaitTime : idleTime));
            PoseFigure(player, feet);
        }

        private Vector2 WalkOnPaths(Vector2 at, Vector2 delta)
        {
            int steps = Mathf.Max(1, Mathf.CeilToInt(delta.magnitude / 2));
            for (int i = 0; i < steps; i++)
            {
                Vector2 x = at + Vector2.right * (delta.x / steps);
                if (CanStand(x)) at = x;
                Vector2 y = at + Vector2.up * (delta.y / steps);
                if (CanStand(y)) at = y;
            }
            return at;
        }

        private void UpdateCamera(float dt)
        {
            float halfY = Mathf.Min(map.height * .5f, villageCamera.orthographicSize * map.pixelsPerUnit);
            float halfX = Mathf.Min(map.width * .5f, villageCamera.orthographicSize * map.pixelsPerUnit * villageCamera.aspect);
            float extentX = Mathf.Abs(viewCos) * halfX + Mathf.Abs(viewSin) * halfY;
            float extentY = Mathf.Abs(viewSin) * halfX + Mathf.Abs(viewCos) * halfY;
            if (dt > 0)
            {
                var velocity = Vector2.ClampMagnitude((feet - previousFeet) / dt, WalkSpeed);
                lead = Vector2.SmoothDamp(lead, velocity * .32f, ref leadVelocity, .28f, Mathf.Infinity, dt);
                var centre = PartyCameraTarget(dt);
                if (flatView && councilPhase == CouncilPhase.Ringing)
                    centre = CouncilBellDoor + FromScreen(Vector2.down * 22);
                cameraFocus = Vector2.SmoothDamp(cameraFocus, centre + lead, ref cameraVelocity, .19f, Mathf.Infinity, dt);
            }
            cameraFocus.x = Mathf.Clamp(cameraFocus.x, extentX, map.width - extentX);
            cameraFocus.y = Mathf.Clamp(cameraFocus.y, extentY, map.height - extentY);
            villageCamera.transform.position = World(cameraFocus) + Vector3.back * 10;
        }
    }
}
