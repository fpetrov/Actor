using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    // This component is present only on the painted eight-bearing scene.
    // The world and its passage map keep the coordinates of the original drawing.
    [DisallowMultipleComponent, RequireComponent(typeof(FordVillage))]
    public sealed class FordFlatVillage : MonoBehaviour
    {
        [Serializable] private sealed class Album
        {
            public int pixelsPerUnit;
            public Plate[] views;
        }

        [Serializable] private sealed class SoftInk { public string[] drawings; }

        [Serializable] private sealed class Plate
        {
            public string name, texture;
            public int width, height, phases = 1;
            public float pivotX, pivotY;
            // Bounds on the ground in the map artist's coordinates (Y increases south).
            public float[] footprint, northRailBounds, southRailBounds;
            [NonSerialized] public Sprite[] frames, northRail, southRail;
            [NonSerialized] public Texture2D atlas, emission, lightFoot, turnInk, turnSite, turnIndex;
            [NonSerialized] public bool garden, nativeSoft;
        }

        private sealed class Placed
        {
            public Plate plate;
            public Vector2 origin;
            public SpriteRenderer body, northRail, southRail;
            public int phase, shown = -1;
            public bool mirror;
#if UNITY_ANDROID && !UNITY_EDITOR
            [System.NonSerialized] public float posedAngle = float.NaN;
            [System.NonSerialized] public bool wasEnabled;
#endif
        }

        [SerializeField] private Vector2 startAt = new(894,714);
        internal Vector2 StartAt => startAt;
        private readonly Dictionary<string, Plate> plates = new();
        private readonly Dictionary<Texture, Plate> sheets = new();
        private readonly Dictionary<Sprite, (Plate, int)> sourceFrames = new();
        private readonly Dictionary<SpriteRenderer, Placed> byRenderer = new();
        private readonly List<Placed> placements = new();
        private readonly Dictionary<SpriteRenderer,SpriteRenderer> paintEdges = new();
        private readonly Dictionary<Material,Material> edgeMaterials = new();
        private readonly HashSet<string> nativeSoftPaint = new();
        private readonly HashSet<Texture> softBillboardSheets = new();
        private readonly List<SpriteRenderer> softBillboards = new();
        private MaterialPropertyBlock edgeProperties;
        private bool betweenBearings;
        private readonly List<Sprite> allocated = new();
        private float ppu;
        private int requestedStep, heldDirection;
        private float nextHeldTurn;
        private float zoomTarget;
        internal int TargetBearing { get; private set; }
        public int CurrentBearing { get; private set; }
        public float CameraAngle { get; private set; }
        public int DrawingCount => plates.Count;

        internal static Dictionary<string, Rect> GroundBounds()
        {
            var result = new Dictionary<string, Rect>();
            foreach (string category in new[] { "Buildings", "Objects" })
            {
                var book = Resources.Load<TextAsset>("FordFlat/" + category + "/Drawings");
                foreach (var plate in JsonUtility.FromJson<Album>(book.text).views)
                {
                    var f = plate.footprint;
                    result.Add(plate.name, Rect.MinMaxRect(f[0], f[1], f[2], f[3]));
                }
            }
            return result;
        }

#if UNITY_ANDROID && !UNITY_EDITOR
        private int previousFrameRate;

        private void OnEnable()
        {
            previousFrameRate = Application.targetFrameRate;
            Application.targetFrameRate = 60;
        }

        private void OnDisable() => Application.targetFrameRate = previousFrameRate;
#endif

        public bool TryGetFrame(string asset, int bearing, out Sprite sprite)
        {
            sprite = null;
            if (!plates.TryGetValue(asset, out var plate)) return false;
            sprite = plate.frames[bearing & 7];
            return true;
        }

        internal void Prepare(FordVillage.Drawing[] drawings, int pixelsPerUnit)
        {
            ppu = pixelsPerUnit;
            edgeProperties = new MaterialPropertyBlock();
            var soft=Resources.Load<TextAsset>("FordFlat/SoftInk");
            nativeSoftPaint.UnionWith(JsonUtility.FromJson<SoftInk>(soft.text).drawings);
            LoadAlbum("Buildings");
            LoadAlbum("Objects");
            foreach (var drawing in drawings)
            {
                if (!plates.TryGetValue(drawing.name, out var plate))
                {
                    // Residents can fade in cold weather, including their opaque winter poses.
                    if (nativeSoftPaint.Contains(drawing.name) || (drawing.name.EndsWith("Winter") &&
                        nativeSoftPaint.Contains(drawing.name.Substring(0,drawing.name.Length-6))))
                    {
                        softBillboardSheets.Add(drawing.still.texture);
                        foreach (var clip in drawing.motions)
                            foreach (var frame in clip.frames) softBillboardSheets.Add(frame.texture);
                    }
                    continue;
                }
                MapSource(plate, drawing.still, 0);
                int next = 1;
                foreach (var motion in drawing.motions)
                    foreach (var frame in motion.frames)
                        if (!sourceFrames.ContainsKey(frame)) MapSource(plate, frame, next++);
            }
        }

        private void LoadAlbum(string section)
        {
            string folder = "FordFlat/" + section + "/";
            var manifest = Resources.Load<TextAsset>(folder + "Drawings");
            if (!manifest) throw new InvalidOperationException("Missing directional drawings at " + folder);
            var album = JsonUtility.FromJson<Album>(manifest.text);
            if (album.pixelsPerUnit != ppu) throw new InvalidOperationException("Drawing scale differs from the village map in " + folder);
            foreach (var p in album.views)
            {
                string path = folder + p.texture;
                p.atlas = Resources.Load<Texture2D>(path);
                p.frames = Slice(p, p.atlas, p.name);
                p.lightFoot = Resources.Load<Texture2D>(path + "-LightFoot");
                p.turnInk = Resources.Load<Texture2D>(path + "-TurnInk");
                p.turnSite = Resources.Load<Texture2D>(path + "-TurnSite");
                p.turnIndex = Resources.Load<Texture2D>(path + "-TurnIndex");
                if (!p.turnInk || !p.turnSite || !p.turnIndex)
                    throw new InvalidOperationException("Missing intermediate drawings at " + path);
                if (section == "Buildings" || p.name == "LampPost") p.emission = Resources.Load<Texture2D>(path + "-Emission");
                p.nativeSoft = nativeSoftPaint.Contains(p.name);
                p.garden = p.name is "HerbCottage" or "FerryHouse" or "Shrine";
                if (p.garden && p.phases != 2) throw new InvalidOperationException("Missing bare facade on " + p.name);
                if (p.name is "Footbridge" or "RepairBridge")
                {
                    if (p.northRailBounds?.Length != 4 || p.southRailBounds?.Length != 4)
                        throw new InvalidOperationException("Missing rail footprints on "+p.name);
                    p.northRail = Slice(p, Resources.Load<Texture2D>(path + "-NorthRail"), p.name + " north rail");
                    p.southRail = Slice(p, Resources.Load<Texture2D>(path + "-SouthRail"), p.name + " south rail");
                }
                if (p.footprint == null || p.footprint.Length != 4)
                    throw new InvalidOperationException("Missing ground footprint for " + p.name);
                plates.Add(p.name, p);
                sheets.Add(p.atlas, p);
                if (p.northRail != null)
                {
                    sheets.Add(p.northRail[0].texture, p);
                    sheets.Add(p.southRail[0].texture, p);
                }
            }
        }

        private Sprite[] Slice(Plate p, Texture2D atlas, string title)
        {
            if (!atlas) throw new InvalidOperationException("Missing eight-bearing atlas for " + title);
            int columns = atlas.width == 8 * p.width ? 8 : 4;
            int rowsPerPhase = 8 / columns;
            if (p.phases < 1 || atlas.width != columns * p.width || atlas.height != rowsPerPhase * p.height * p.phases)
                throw new InvalidOperationException($"{title}: atlas {atlas.width}×{atlas.height} cannot hold {p.phases} sets of eight {p.width}×{p.height} cels.");
            var sprites = new Sprite[8*p.phases];
            Vector2 pivot = new(p.pivotX/p.width, 1 - p.pivotY/p.height);
            for (int i = 0; i < sprites.Length; i++)
            {
                Rect bounds = new(i%columns*p.width, atlas.height-(i/columns+1)*p.height, p.width, p.height);
                var sprite = Sprite.Create(atlas, bounds, pivot, ppu, 0, SpriteMeshType.FullRect);
                sprite.name = title + " " + (i%8*45) + "° · " + i/8;
                sprites[i] = sprite;
                allocated.Add(sprite);
            }
            return sprites;
        }

        private void MapSource(Plate p, Sprite original, int inClip)
        {
            int index = 0;
            if (p.phases > 1)
            {
                string name = original.name;
                int split = name.LastIndexOf('_');
                if (split < 0 || !int.TryParse(name.Substring(split+1), out index)) index = inClip;
                if (index < 0 || index >= p.phases)
                    throw new InvalidOperationException("Unknown native animation cel " + p.name + " / " + name);
            }
            sourceFrames.Add(original, (p,index));
        }

        internal bool HasGarden(string name) => plates.TryGetValue(name, out var p) && p.garden;

        internal Sprite Resolve(SpriteRenderer ink, Sprite source)
        {
            if (!sourceFrames.TryGetValue(source, out var selected)) return source;
            if (!byRenderer.TryGetValue(ink, out var placed))
            {
                placed = new Placed { body = ink, plate = selected.Item1 };
                byRenderer.Add(ink, placed);
            }
            placed.phase = selected.Item2;
            return Choose(placed);
        }

        private Sprite Choose(Placed item)
        {
            int angle = item.body.flipX ? (-CurrentBearing & 7) : CurrentBearing;
            int index = item.phase*8 + angle;
            if (index != item.shown)
            {
                item.shown = index;
                if (paintEdges.TryGetValue(item.body,out var edge)) edge.sprite=item.plate.frames[index];
                if (item.northRail)
                {
                    item.northRail.sprite = item.plate.northRail[index];
                    item.southRail.sprite = item.plate.southRail[index];
                    paintEdges[item.northRail].sprite=item.northRail.sprite;
                    paintEdges[item.southRail].sprite=item.southRail.sprite;
                }
            }
            return item.plate.frames[index];
        }

        internal bool Attach(SpriteRenderer ink, Vector2 position, FordVillage village)
        {
            if (!byRenderer.TryGetValue(ink, out var placed)) return false;
            placed.origin = position;
            placements.Add(placed);
            var properties = new MaterialPropertyBlock();
            Vector2 sources = village.FlatWindowSources(position,placed.plate.footprint);
            properties.SetVector("_FordPaintOrigin", new Vector4(position.x/ppu,-position.y/ppu,1,sources.x));
            properties.SetVector("_FordCelSources", sources);
            ink.SetPropertyBlock(properties);
            if (placed.plate.northRail != null)
            {
                SpriteRenderer Rail(string name, Sprite frame)
                {
                    var child = new GameObject(name);
                    child.transform.SetParent(ink.transform.parent, false);
                    var renderer = child.AddComponent<SpriteRenderer>();
                    village.SetFlatRail(renderer, frame);
                    renderer.SetPropertyBlock(properties);
                    AddPaintEdge(renderer,properties);
                    return renderer;
                }
                placed.northRail = Rail(ink.name + " north rail", placed.plate.northRail[placed.shown]);
                placed.southRail = Rail(ink.name + " south rail", placed.plate.southRail[placed.shown]);
            }
            else AddPaintEdge(ink,properties);
            return true;
        }

        private void AddPaintEdge(SpriteRenderer surface, MaterialPropertyBlock properties)
        {
            var go=new GameObject("Paint edge");
            go.transform.SetParent(surface.transform,false);
            go.layer=surface.gameObject.layer;
            var edge=go.AddComponent<SpriteRenderer>();
            edge.enabled=false;
            edge.sprite=surface.sprite;
            edge.sharedMaterial=EdgeMaterial(surface.sharedMaterial);
            edge.SetPropertyBlock(properties);
            paintEdges.Add(surface,edge);
        }

#if UNITY_ANDROID || UNITY_EDITOR
        internal void UseMobileBackupForEdges(Shader shader)
        {
            foreach (var edge in edgeMaterials.Values) edge.shader = shader;
        }
#endif

        private Material EdgeMaterial(Material material)
        {
            if (!edgeMaterials.TryGetValue(material,out var edge))
            {
                edge=new Material(material) { hideFlags=HideFlags.DontSave };
                edge.SetFloat("_FordInkPass",2);
                edge.SetInt("_FordDepthWrite",0);
                edgeMaterials.Add(material,edge);
            }
            return edge;
        }

        internal void BindBillboard(SpriteRenderer surface)
        {
            if (!softBillboardSheets.Contains(surface.sprite.texture)) return;
            if (!paintEdges.TryGetValue(surface,out var edge))
            {
                surface.GetPropertyBlock(edgeProperties);
                AddPaintEdge(surface,edgeProperties);
                softBillboards.Add(surface);
            }
            else
            {
                edge.sharedMaterial=EdgeMaterial(surface.sharedMaterial);
                edge.sprite=surface.sprite;
            }
        }

        private void LateUpdate()
        {
            // Residents and wildlife change poses, opacity and draw order after the camera update.
            for (int i=softBillboards.Count-1;i>=0;i--)
            {
                var surface=softBillboards[i];
                if (!surface)
                {
                    paintEdges.Remove(surface);
                    softBillboards.RemoveAt(i);
                    continue;
                }
                var edge=paintEdges[surface];
                edge.enabled=surface.enabled && surface.sprite && softBillboardSheets.Contains(surface.sprite.texture);
                if (!edge.enabled) continue;
                SyncPaintEdge(surface,edge);
                surface.GetPropertyBlock(edgeProperties);
                edge.SetPropertyBlock(edgeProperties);
            }
        }

        internal void Configure(Material material, Texture texture, HashSet<Texture> covers,
            HashSet<Texture> ground, HashSet<Texture> windows, Dictionary<string, FordVillage.Drawing> library)
        {
            if (!sheets.TryGetValue(texture, out var p))
            {
                if (softBillboardSheets.Contains(texture)) material.SetFloat("_FordInkPass",1);
                return;
            }
            Texture original = library[p.name].still.texture;
            bool rail = p.atlas != texture;
            bool deck = !rail && p.northRail != null;
#if UNITY_ANDROID
            material.EnableKeyword(deck ? "FORD_BRIDGE_DECK" : p.garden ? "FORD_GARDEN" : "FORD_DRAWING");
#endif
            if (deck)
            {
                material.SetTexture("_FordNorthRail",p.northRail[0].texture);
                material.SetTexture("_FordSouthRail",p.southRail[0].texture);
            }
            else
            {
                material.EnableKeyword("FORD_CEL_DEPTH");
                material.SetFloat("_FordInkPass",1);
            }
            material.SetFloat("_FordSolidCover", (rail || (covers.Contains(original) && p.northRail == null)) ? 1 : 0);
            material.SetFloat("_FordSurface", p.name=="LampPost" ? 3 : ground.Contains(original) ? 1 : windows.Contains(original) ? 2 : 0);
            if (p.lightFoot)
            {
                var f = p.footprint;
                material.SetTexture("_FordLightFoot",p.lightFoot);
                material.SetVector("_FordFootBounds", new Vector4(f[0],f[1],f[2],f[3]));
                material.SetFloat("_FordUseLightFoot",1);
            }
            // The three turn sheets hold the artist's native pixels, with identical tiles
            // shared across animation phases. The eight editable cels are used at rest.
            const int pad = 16;
            material.SetTexture("_FordTurnInk", p.turnInk);
            material.SetTexture("_FordTurnSite", p.turnSite);
            material.SetTexture("_FordTurnIndex", p.turnIndex);
            int railId = rail ? (texture == p.northRail[0].texture ? 1 : 2) : deck ? -1 : 0;
            material.SetVector("_FordTurnSize", new Vector4(p.width,p.height,pad,railId));
            material.SetVector("_FordAtlasPhases", new Vector4(texture.width / (8f * p.width), p.phases, 0, 0));
            material.SetVector("_FordTurnLayout", new Vector4((p.width*.5f-p.pivotX)/ppu,
                (p.pivotY-p.height*.5f)/ppu, Mathf.CeilToInt((p.width+2*pad)/8f), Mathf.CeilToInt((p.height+2*pad)/8f)));
            // Select the drawn glass in the currently displayed image, including gable windows.
            material.SetFloat("_FordUseCelGlass", p.emission && (windows.Contains(original) || p.name=="LampPost") ? 1 : 0);
            if (p.emission) material.SetTexture("_FordCelGlass", p.emission);
            if (p.garden) material.SetFloat("_FordGardenOffset", -.5f);
        }

        public void RequestTurn(int step) => requestedStep += step;

        internal int TakeTurn(int keyStep, int held)
        {
            if (held != heldDirection || keyStep != 0)
            {
                nextHeldTurn = Time.unscaledTime + .43f;
                heldDirection = held;
            }
            else if (held != 0 && Time.unscaledTime >= nextHeldTurn)
            {
                nextHeldTurn = Time.unscaledTime + .34f;
                keyStep = held;
            }
            int amount = keyStep + requestedStep;
            requestedStep = 0;
            TargetBearing = (TargetBearing + amount) & 7;
            return amount;
        }

        private static readonly int TurnPoseId=Shader.PropertyToID("_FordTurnPose");
        private static readonly int TurnDeltaId=Shader.PropertyToID("_FordTurnDelta");

        internal void SetAngle(float angle)
        {
            CameraAngle = Mathf.Repeat(angle,360);
            CurrentBearing = Mathf.FloorToInt(CameraAngle/45f + .5f) & 7;
            const float radiansPerTick=Mathf.PI/64;
            float tick=CameraAngle*(128f/360);
            int lower=Mathf.FloorToInt(tick);
            float fromKey=Mathf.Abs(Mathf.DeltaAngle(CameraAngle,45*CurrentBearing))*(128f/360);
            bool turning=fromKey>.00001f;
#if UNITY_ANDROID
            if (turning != betweenBearings)
            {
                if (turning) Shader.EnableKeyword("FORD_CAMERA_TURN");
                else Shader.DisableKeyword("FORD_CAMERA_TURN");
            }
#endif
            betweenBearings=turning;
            Shader.SetGlobalVector(TurnPoseId,new Vector4(lower,tick-lower,betweenBearings ? 1 : 0,
                Mathf.SmoothStep(0,1,Mathf.Clamp01(fromKey))));
            float radians=CameraAngle*Mathf.Deg2Rad;
            float c=Mathf.Cos(radians),s=Mathf.Sin(radians);
            Shader.SetGlobalVector(TurnDeltaId,new Vector4(c-Mathf.Cos(lower*radiansPerTick),
                s-Mathf.Sin(lower*radiansPerTick),c-Mathf.Cos((lower+1)*radiansPerTick),s-Mathf.Sin((lower+1)*radiansPerTick)));
        }

        internal void Zoom(Camera camera, float scroll, float dt)
        {
            if (zoomTarget == 0) zoomTarget = camera.orthographicSize;
            if (scroll != 0) zoomTarget = Mathf.Clamp(zoomTarget*Mathf.Exp(-Mathf.Clamp(scroll*.1f,-1,1)*.15f),2.15f,5.8f);
            camera.orthographicSize = Mathf.Lerp(camera.orthographicSize, zoomTarget, 1-Mathf.Exp(-12*dt));
        }

        internal void Pose(float cosine, float sine, Quaternion upright)
        {
            foreach (var item in placements)
            {
                var ink = item.body;
                bool flip = ink.flipX;
#if UNITY_ANDROID && !UNITY_EDITOR
                bool enabled = ink.enabled;
                // Resolve() already advances animation cels. The registration of a static
                // prop only changes when the camera turns or the prop flips.
                if (item.posedAngle == CameraAngle && item.mirror == flip && item.wasEnabled == enabled) continue;
                item.posedAngle = CameraAngle;
                item.wasEnabled = enabled;
#endif
                if (item.mirror != flip)
                {
                    var properties = new MaterialPropertyBlock();
                    ink.GetPropertyBlock(properties);
                    properties.SetFloat("_FordFootSign", flip ? -1 : 1);
                    ink.SetPropertyBlock(properties);
                    if (paintEdges.TryGetValue(ink,out var edge)) edge.SetPropertyBlock(properties);
                    if (item.northRail)
                    {
                        item.northRail.SetPropertyBlock(properties);
                        item.southRail.SetPropertyBlock(properties);
                        paintEdges[item.northRail].SetPropertyBlock(properties);
                        paintEdges[item.southRail].SetPropertyBlock(properties);
                    }
                    item.mirror = flip;
                }
                ink.sprite = Choose(item);
                Vector3 origin = new(item.origin.x/ppu,-item.origin.y/ppu,0);
                if (item.northRail)
                {
                    ink.sortingOrder = -2100;
                    ink.transform.SetLocalPositionAndRotation(origin + Vector3.forward*5, upright);
                    void PoseRail(SpriteRenderer rail, float[] bounds)
                    {
                        rail.flipX = ink.flipX;
                        float depth = CentreDepth(item,cosine,sine,bounds);
                        Sort(rail, origin, upright, depth, item.plate.nativeSoft);
                    }
                    PoseRail(item.northRail,item.plate.northRailBounds);
                    PoseRail(item.southRail,item.plate.southRailBounds);
                }
                else
                {
                    var f = item.plate.footprint;
                    float depth = CentreDepth(item,cosine,sine,f);
                    Sort(ink,origin,upright,depth,item.plate.nativeSoft);
                }
            }
        }

        private static float CentreDepth(Placed item, float cosine, float sine, float[] bounds)
        {
            // A stable draw order breaks ties on coplanar texels. Depth testing
            // handles overlaps along the full footprint, independent of the traveller.
            float x = (bounds[0]+bounds[2])*.5f;
            float y = (bounds[1]+bounds[3])*.5f;
            return sine*(item.origin.x+(item.body.flipX ? -x : x))+cosine*(item.origin.y+y);
        }

        private void Sort(SpriteRenderer renderer, Vector3 origin, Quaternion upright, float depth, bool nativeSoft)
        {
            int order = 3200 + Mathf.RoundToInt(depth);
            origin.z = -(order-3200)*.001f;
            renderer.transform.SetLocalPositionAndRotation(origin,upright);
            renderer.sortingOrder = order;
            var edge=paintEdges[renderer];
            edge.enabled=(betweenBearings || nativeSoft) && renderer.enabled;
            if (!edge.enabled) return;
            SyncPaintEdge(renderer,edge);
        }

        private static void SyncPaintEdge(SpriteRenderer renderer, SpriteRenderer edge)
        {
            edge.sortingLayerID=renderer.sortingLayerID;
            edge.sortingOrder=renderer.sortingOrder+8000;
            edge.flipX=renderer.flipX;
            edge.flipY=renderer.flipY;
            edge.color=renderer.color;
        }

        private void OnDestroy()
        {
#if UNITY_ANDROID
            if (betweenBearings) Shader.DisableKeyword("FORD_CAMERA_TURN");
#endif
            foreach (var sprite in allocated) Destroy(sprite);
            foreach (var material in edgeMaterials.Values) if (material) Destroy(material);
        }
    }
}
