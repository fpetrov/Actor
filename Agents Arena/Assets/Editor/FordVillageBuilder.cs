using System;
using System.IO;
using System.Linq;
using System.Reflection;
using Actor.Presentation;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEditor.U2D.Aseprite;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Actor.Editor
{
    public static class FordVillageBuilder
    {
        private const string Art = "Assets/Art/Ford";
        private const string Map = Art + "/Map/";
        private const string ScenePath = "Assets/Scenes/BellAtTheFord.unity";

        [MenuItem("ACTOR/Ford/Rebuild village art scene")]
        public static void Build()
        {
            var paths = Directory.GetFiles(Art, "*.aseprite", SearchOption.AllDirectories).OrderBy(p => p, StringComparer.Ordinal).ToArray();
            var drawings = paths.Select(ReadDrawing).ToArray();
            foreach (string name in new[] { "Ground", "LanternLight", "VillagePassage", "LightSources", "Joinery" }) ConfigureMapImage(name);
            var single = Application.isBatchMode || SceneManager.GetActiveScene().path == "";
            if (single && !Application.isBatchMode && !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, single ? NewSceneMode.Single : NewSceneMode.Additive);
            SceneManager.SetActiveScene(scene);
            var world = new GameObject("Bell at the Ford").AddComponent<FordVillage>();
            const string materialPath = Art + "/FordPixel.mat";
            var pixelMaterial = AssetDatabase.LoadAssetAtPath<Material>(materialPath);
            var lightShader = Shader.Find("Actor/Ford/Window Light");
            if (!lightShader || ShaderUtil.ShaderHasError(lightShader)) throw new InvalidDataException("Ford lighting shader failed to compile.");
            if (pixelMaterial == null)
            {
                pixelMaterial = new Material(lightShader);
                AssetDatabase.CreateAsset(pixelMaterial, materialPath);
            }
            if (pixelMaterial.shader != lightShader)
            {
                pixelMaterial.shader = lightShader;
                EditorUtility.SetDirty(pixelMaterial);
            }
            world.weatherShader = Shader.Find("Actor/Ford/Night Weather");
            if (!world.weatherShader || ShaderUtil.ShaderHasError(world.weatherShader)) throw new InvalidDataException("Ford weather shader failed to compile.");
            world.pixelMaterial = pixelMaterial;
            world.drawings = drawings;
            world.hareTrails = AssetDatabase.LoadAssetAtPath<TextAsset>(Map + "HareTrails.bytes");
            world.runeClearings = AssetDatabase.LoadAssetAtPath<TextAsset>(Map + "RuneClearings.json");
            world.layout = AssetDatabase.LoadAssetAtPath<TextAsset>(Map + "Village.json");
            world.ground = AssetDatabase.LoadAssetAtPath<Sprite>(Map + "Ground.png");
            world.lanternLight = AssetDatabase.LoadAssetAtPath<Sprite>(Map + "LanternLight.png");
            world.lightOwners = AssetDatabase.LoadAssetAtPath<Texture2D>(Map + "LightSources.png");
            world.paths = AssetDatabase.LoadAssetAtPath<Texture2D>(Map + "VillagePassage.png");
            world.villageGeometry = AssetDatabase.LoadAssetAtPath<TextAsset>(Map + "VillageGeometry.bytes");
            world.joinery = AssetDatabase.LoadAssetAtPath<Texture2D>(Map + "Joinery.png");
            var camera = new GameObject("Village camera").AddComponent<Camera>();
            camera.tag = "MainCamera";
            camera.gameObject.AddComponent<AudioListener>();
            world.thunderClip = AssetDatabase.LoadAssetAtPath<AudioClip>(Art + "/Effects/ValleyThunder.wav");
            camera.orthographic = true;
            camera.orthographicSize = 2.9f;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = new Color32(34, 32, 42, 255);
            camera.transform.position = new Vector3(30, -24, -10);
            world.villageCamera = camera;
            var layout = JsonUtility.FromJson<FordVillage.Layout>(world.layout.text);
            if (!world.ground || !world.lanternLight || !world.lightOwners || world.lightOwners.width != layout.width || world.lightOwners.height != layout.height || world.paths.width != layout.width || world.paths.height != layout.height)
                throw new InvalidDataException("Missing village map layers or mismatched navigation mask.");
            var lookup = drawings.ToDictionary(d => d.name);
            foreach (var p in layout.objects)
            {
                var drawing = lookup[p.asset];
                if (string.IsNullOrEmpty(p.clip)) continue;
                string[] tags = p.clip == "Wind" ? new[] { "Calm", "GustWest", "GustEast" } : new[] { p.clip };
                foreach (var tag in tags)
                    if (drawing.Find(tag) == null) throw new InvalidDataException(p.asset + " lacks " + tag);
            }
            if (!EditorSceneManager.SaveScene(scene, ScenePath)) throw new IOException(ScenePath);
            if (Application.isBatchMode) VerifyRuntimeArt(world);
            if (!single) EditorSceneManager.CloseScene(scene, true);
            AssetDatabase.SaveAssets();
            Debug.Log($"FORD_ART_OK {drawings.Length} drawings, {drawings.Sum(d => d.motions.Length)} imported clips, {layout.objects.Length} placements");
        }

        private static void VerifyRuntimeArt(FordVillage world)
        {
            VerifyFoliageAtlases(world.drawings);
            var drawings = world.drawings.ToDictionary(drawing => drawing.name);
            void RequireFrames(string drawing, string tag, int count)
            {
                var clip = drawings[drawing].Find(tag);
                if (clip == null || clip.frames.Distinct().Count() < count)
                    throw new InvalidDataException($"{drawing} requires {count} animation poses for {tag}.");
            }
            foreach (var face in new[] { "North", "East", "South", "West" })
            {
                RequireFrames("Wolf", "Run" + face, 24);
                RequireFrames("Wolf", "Lunge" + face, 17);
            }
            RequireFrames("Hare", "Bound", 20);
            foreach (var bird in new[] { "Robin", "Tit", "Magpie" })
            {
                RequireFrames(bird, "Flight", 16);
                RequireFrames(bird, "Hop", 12);
            }
            // Preview the runtime poses on this unsaved edit-mode instance. SendMessage
            // goes through Unity's Play lifecycle and asserts for edit-mode behaviours.
            T Preview<T>(string method) where T : Delegate => (T)typeof(FordVillage)
                .GetMethod(method, BindingFlags.NonPublic | BindingFlags.Instance).CreateDelegate(typeof(T), world);
            Preview<Action>("Start")();
            var animate = Preview<Action<float>>("AnimateScenery");
            animate(0f);
            var plants = world.GetComponentsInChildren<SpriteRenderer>()
                .Where(r => r.name is "Fir" or "BentFir" or "Oak" or "Birch" or "Reeds" or "MeadowGrass" or "SilverGrass" or "Sedge").ToArray();
            var resting = plants.Select(r => r.sprite).ToArray();
            var bend = new MaterialPropertyBlock();
            int peak = 0;
            for (int i = 1; i <= 100; i++)
            {
                animate(i * .15f);
                int active = 0;
                for (int k = 0; k < plants.Length; k++)
                {
                    plants[k].GetPropertyBlock(bend);
                    if (plants[k].sprite != resting[k] || Mathf.Abs(bend.GetVector("_FordBend").x) > .35f) active++;
                }
                peak = Mathf.Max(peak, active);
            }
            if (peak == 0 || peak == plants.Length) throw new InvalidDataException("Spatial wind verification failed.");
            // Exercise the saved dusk composition, including the automatic lamp and facade illumination.
            var settings = new SerializedObject(world);
            settings.FindProperty("timeOfDay").floatValue = .79f;
            settings.ApplyModifiedPropertiesWithoutUndo();
            Preview<Action>("Update")();
            var target = RenderTexture.GetTemporary(848, 528, 24);
            var old = RenderTexture.active;
            var camera = world.villageCamera;
            camera.targetTexture = target;
            camera.Render();
            RenderTexture.active = target;
            var capture = new Texture2D(target.width, target.height, TextureFormat.RGB24, false);
            capture.ReadPixels(new Rect(0, 0, target.width, target.height), 0, 0);
            capture.Apply();
            // A shared ground texture bound to every renderer can pass clip and wind checks.
            // The north bank and bakery must retain their own warm pixels in the composed frame.
            int amberPixels = capture.GetPixels32().Count(c => c.r > 176 && c.r - c.b > 45);
            if (amberPixels < 80) throw new InvalidDataException("Missing lantern or window pixels in the rendered village.");
            var directory = Path.GetFullPath("../build/ford-art");
            Directory.CreateDirectory(directory);
            File.WriteAllBytes(Path.Combine(directory, "UnityFrame.png"), capture.EncodeToPNG());
            camera.targetTexture = null;
            RenderTexture.active = old;
            RenderTexture.ReleaseTemporary(target);
            UnityEngine.Object.DestroyImmediate(capture);
            Debug.Log($"FORD_WIND_OK up to {peak} plants changed together across {plants.Length} sampled plants");
        }

        private static void VerifyFoliageAtlases(FordVillage.Drawing[] drawings)
        {
            foreach (var plant in drawings.Where(d => d.Find("Calm") != null))
            {
                var atlas = plant.still.texture;
                var target = RenderTexture.GetTemporary(atlas.width, atlas.height, 0, RenderTextureFormat.ARGB32);
                var previous = RenderTexture.active;
                var copy = new Texture2D(atlas.width, atlas.height, TextureFormat.RGBA32, false);
                try
                {
                    Graphics.Blit(atlas, target);
                    RenderTexture.active = target;
                    copy.ReadPixels(new Rect(0, 0, atlas.width, atlas.height), 0, 0);
                    var pixels = copy.GetPixels32();
                    int CountInk(Sprite pose)
                    {
                        var rect = pose.rect;
                        int count = 0;
                        for (int y = (int)rect.y; y < (int)rect.yMax; y++)
                            for (int x = (int)rect.x; x < (int)rect.xMax; x++)
                                if (pixels[y * atlas.width + x].a > 127) count++;
                        return count;
                    }
                    int resting = CountInk(plant.still);
                    foreach (var pose in plant.motions.Where(m => m.name.StartsWith("Gust"))
                                 .SelectMany(m => m.frames).Distinct())
                        if (resting == 0 || pose.texture != atlas || CountInk(pose) < resting * .94f)
                            throw new InvalidDataException($"Missing foliage pixels in {plant.name}/{pose.name}.");
                }
                finally
                {
                    RenderTexture.active = previous;
                    RenderTexture.ReleaseTemporary(target);
                    UnityEngine.Object.DestroyImmediate(copy);
                }
            }
        }

        private static FordVillage.Drawing ReadDrawing(string path)
        {
            path = path.Replace('\\', '/');
            bool actor = path.Contains("/Actors/");
            var importer = (AsepriteImporter)AssetImporter.GetAtPath(path);
            // Keep thin disconnected leaves on a quad. An internal texel border also asks
            // the Aseprite importer to refresh previously cached frame rects after repacking.
            bool leaves = path.Contains("/Woodland/");
            string name = Path.GetFileNameWithoutExtension(path);
            bool bird = name is "Robin" or "Tit" or "Magpie";
            bool animal = name == "Hare" || bird;
            // Preserve the painted eye, wing bars and ear tips at their smaller world scale.
            float pixelsPerUnit = bird ? 54f : name == "Hare" ? 64f : 32f;
            bool fullFrame = leaves || actor || animal;
            uint padding = 2;
            if (actor || animal)
            {
                // The importer may retain old UV rectangles when the poses change but the
                // packed sheet stays the same size. Changing even padding refreshes them
                // and preserves integer canvas pivots on the native pixel grid.
                string stamp = "FordArt/" + Hash128.Compute(File.ReadAllBytes(path));
                var metadata = importer.userData.Split('\n');
                bool changed = !metadata.Contains(stamp);
                if (changed)
                {
                    var other = metadata.Where(line => line.Length > 0 && !line.StartsWith("FordArt/", StringComparison.Ordinal));
                    importer.userData = string.Join("\n", other.Append(stamp));
                }
                padding = changed ? (importer.spritePadding == 2 ? 4u : 2u)
                    : importer.spritePadding == 4 ? 4u : 2u;
            }
            Vector2 pivot = new(.5f, actor ? 7f / 52 : 0);
            if (importer.spritePixelsPerUnit != pixelsPerUnit || importer.pivotSpace != PivotSpaces.Canvas ||
                importer.pivotAlignment != SpriteAlignment.Custom || importer.customPivotPosition != pivot || importer.filterMode != FilterMode.Point ||
                (fullFrame && (importer.spritePadding != padding || importer.spriteMeshType != SpriteMeshType.FullRect)))
            {
                if (fullFrame)
                {
                    importer.spriteMeshType = SpriteMeshType.FullRect;
                    importer.spritePadding = padding;
                }
                importer.spritePixelsPerUnit = pixelsPerUnit;
                importer.pivotSpace = PivotSpaces.Canvas;
                importer.pivotAlignment = SpriteAlignment.Custom;
                importer.customPivotPosition = pivot;
                importer.filterMode = FilterMode.Point;
                importer.SaveAndReimport();
            }
            var assets = AssetDatabase.LoadAllAssetsAtPath(path);
            var first = assets.OfType<Sprite>().OrderBy(s => s.name, StringComparer.Ordinal).First();
            var clips = assets.OfType<AnimationClip>().Select(clip =>
            {
                var binding = AnimationUtility.GetObjectReferenceCurveBindings(clip).First(b => b.propertyName == "m_Sprite");
                var keys = AnimationUtility.GetObjectReferenceCurve(clip, binding);
                if (keys.Length == 0 || keys.Any(k => k.value is not Sprite)) throw new InvalidDataException(path + "/" + clip.name);
                return new FordVillage.Motion {
                    name = clip.name, length = Mathf.Max(.01f, clip.length),
                    times = keys.Select(k => k.time).ToArray(), frames = keys.Select(k => (Sprite)k.value).ToArray()
                };
            }).OrderBy(c => c.name, StringComparer.Ordinal).ToArray();
            // The importer suppresses animation subassets for a one-frame document.
            using var source = AsepriteReader.ReadFile(path);
            var tags = source.frameData.SelectMany(f => f.chunks).OfType<TagsChunk>()
                .SelectMany(c => c.tagData).OrderBy(t => t.fromFrame).ToArray();
            if (clips.Length == 0 && source.noOfFrames == 1)
                clips = new[] { new FordVillage.Motion { name = tags.Single().name, length = source.frameData[0].frameDuration / 1000f, times = new[] { 0f }, frames = new[] { first } } };
            CheckTimeline(path, clips, source, tags);
            var calm = clips.FirstOrDefault(c => c.name is "Calm" or "IdleSouth" or "Still");
            return new FordVillage.Drawing { name = Path.GetFileNameWithoutExtension(path), still = calm?.frames[0] ?? first, motions = clips };
        }

        private static void CheckTimeline(string path, FordVillage.Motion[] motions, AsepriteFile source, TagData[] tags)
        {
            int next = 0;
            foreach (var tag in tags)
            {
                if (tag.fromFrame != next || tag.toFrame < next || tag.toFrame >= source.noOfFrames)
                    throw new InvalidDataException($"{path}: overlapping or missing frames at {tag.name}");
                var motion = motions.SingleOrDefault(m => m.name == tag.name) ?? throw new InvalidDataException($"{path}: missing clip {tag.name}");
                if (source.noOfFrames > 1)
                {
                    float time = 0;
                    for (int i = tag.fromFrame; i <= tag.toFrame; i++) time += source.frameData[i].frameDuration / 1000f;
                    if (Mathf.Abs(motion.length - time) > .016f) throw new InvalidDataException($"{path}/{tag.name}: duration mismatch");
                }
                next = tag.toFrame + 1;
            }
            if (next != source.noOfFrames) throw new InvalidDataException(path + ": untagged frames");
        }

        private static void ConfigureMapImage(string name)
        {
            var importer = (TextureImporter)AssetImporter.GetAtPath(Map + name + ".png");
            bool mask = name == "VillagePassage";
            bool data = mask || name == "LightSources" || name == "Joinery";
            importer.textureType = data ? TextureImporterType.Default : TextureImporterType.Sprite;
            if (name == "LightSources")
            {
                importer.sRGBTexture = false;
                importer.alphaIsTransparency = false;
                importer.alphaSource = TextureImporterAlphaSource.FromInput;
            }
            if (!data) { importer.spriteImportMode = SpriteImportMode.Single; importer.spritePixelsPerUnit = 32; }
            importer.isReadable = mask;
            importer.npotScale = TextureImporterNPOTScale.None;
            importer.maxTextureSize = 2048;
            importer.textureCompression = TextureImporterCompression.Uncompressed;
            importer.filterMode = FilterMode.Point;
            importer.mipmapEnabled = false;
            importer.wrapMode = TextureWrapMode.Clamp;
            importer.SaveAndReimport();
        }
    }
}
