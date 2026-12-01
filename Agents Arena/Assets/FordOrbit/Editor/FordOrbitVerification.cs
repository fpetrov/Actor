using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;

namespace Actor.Presentation.FordOrbit.Editor
{
    // Run in its own Unity process; the player's editor and open scene stay usable.
    [InitializeOnLoad]
    public static class FordOrbitVerification
    {
        const string ScenePath = "Assets/FordOrbit/Scenes/FordOrbitVillage.unity";
        const string Pending = "FordOrbitVerification.Pending";
        const int ProofLayer = 30;
        static readonly string[] Landmarks =
        {
            "Wayfarers Inn", "Dyers House", "Woodcutters Shed", "Market Cart",
            "Ford Well", "Inn yard fence", "Coppice fence", "Reeve's bridge"
        };

        static FordOrbitWorld world;
        static Keyboard keyboard;
        static Mouse mouse;
        static IEnumerator sequence;
        static string output;
        static int lastFrame;
        static Dictionary<string, Transform> landmarks;
        static Dictionary<Transform, Matrix4x4> fixedTransforms;
        static Dictionary<string, List<int>> inkAreas;
        static readonly Dictionary<string, int[]> DetailPixels = new();
        static readonly List<string> PivotRows = new() { "object\tbearing\tpivotX\tpivotY\tpixelsPerUnit" };
        static readonly List<string> CelCoverage = new() { "landmark\tbearing\tchangedPixels\tsurfacePixels\tratio" };
        static readonly List<string> Reprojected = new() { "landmark\tyaw\tpitch\tpaintPixels\tunderpaintPixels" };
        static readonly Dictionary<string,int[]> OutlineAdditions = new();

        static FordOrbitVerification() => EditorApplication.update += Tick;

        public static void Run()
        {
            if (!Application.isBatchMode) throw new InvalidOperationException("Run this audit in a separate batch editor.");
            EditorSceneManager.OpenScene(ScenePath);
            SessionState.SetBool(Pending, true);
            EditorApplication.delayCall += EditorApplication.EnterPlaymode;
        }

        static void Tick()
        {
            if (!SessionState.GetBool(Pending, false) || !EditorApplication.isPlaying ||
                Time.frameCount < 4 || lastFrame == Time.frameCount) return;
            lastFrame = Time.frameCount;
            try
            {
                if (sequence == null)
                {
                    world = UnityEngine.Object.FindAnyObjectByType<FordOrbitWorld>();
                    Check(world && world.Player && world.ViewCamera, "Scene did not create its player and camera.");
                    string[] args = Environment.GetCommandLineArgs();
                    int index = Array.IndexOf(args, "-fordOrbitProof");
                    output = Path.GetFullPath(index >= 0 ? args[index + 1] : "../build/ford-orbit/proof");
                    Directory.CreateDirectory(output);
                    Directory.CreateDirectory(Path.Combine(output, "cutouts"));
                    sequence = Exercise();
                }
                if (sequence.MoveNext()) return;
                Debug.Log("FORD_ORBIT_VERIFIED");
                Finish(0);
            }
            catch (Exception e)
            {
                Debug.LogException(e);
                Finish(1);
            }
        }

        static void Finish(int code)
        {
            SessionState.SetBool(Pending, false);
            if (keyboard != null) InputSystem.RemoveDevice(keyboard);
            if (mouse != null) InputSystem.RemoveDevice(mouse);
            EditorApplication.Exit(code);
        }

        static void Check(bool condition, string failure)
        {
            if (!condition) throw new InvalidOperationException(failure);
        }

        static float AngleError(float actual, float expected) => Mathf.Abs(Mathf.DeltaAngle(actual, expected));
        static void Press(params Key[] keys) => InputSystem.QueueStateEvent(keyboard, new KeyboardState(keys));

        static IEnumerator Exercise()
        {
            Application.runInBackground = true;
            Time.captureDeltaTime = 1f / 60;
            InputSystem.settings = UnityEngine.Object.Instantiate(InputSystem.settings);
            InputSystem.settings.editorInputBehaviorInPlayMode = InputSettings.EditorInputBehaviorInPlayMode.AllDeviceInputAlwaysGoesToGameView;
            InputSystem.settings.backgroundBehavior = InputSettings.BackgroundBehavior.IgnoreFocus;
            keyboard = InputSystem.AddDevice<Keyboard>();
            keyboard.MakeCurrent();
            for (int i = 0; i < 5; i++) yield return null;

            Vector3 spawn = world.Player.position;
            int initial = world.HeadingStep;
            float baseYaw = world.Yaw;
            CaptureGame("arrival");
            CheckDisplayPixels(1201, 721);
            CheckDisplayPixels(768, 432);
            landmarks = new Dictionary<string, Transform>();
            foreach (string name in Landmarks)
            {
                var root = world.Root.GetComponentsInChildren<Transform>().FirstOrDefault(t => t.name == name);
                Check(root, "Missing architecture group: " + name);
                landmarks[name] = root;
            }
            var colliders = world.Root.GetComponentsInChildren<BoxCollider>();
            Check(colliders.Length >= 7, "Too few solid obstacles to exercise grounded collision.");
            var anchors = landmarks.Values.SelectMany(t => t.GetComponentsInChildren<MeshRenderer>())
                .Select(r => r.transform).Concat(colliders.Select(c => c.transform)).Distinct();
            fixedTransforms = anchors.ToDictionary(t => t, t => t.localToWorldMatrix);
            inkAreas = Landmarks.ToDictionary(n => n, n => new List<int>());
            var braziers = world.Root.GetComponentInChildren<FordOrbitTorches>();
            Check(braziers && braziers.Count >= 3 && braziers.StandRenderer(2), "Missing the unlit bridge brazier.");
            var stand = braziers.StandRenderer(2);
            for (int i = 0; i < braziers.Count; i++)
                Check(braziers.StandRenderer(i).sharedMaterial == stand.sharedMaterial,
                    "Two brazier placements use different paintings.");

            // Queue events through the same device path as normal play, including before the
            // preceding turn settles. Each press must adjust the pending heading exactly once.
            int pending = initial;
            foreach (var key in new[] { Key.E, Key.E, Key.Q, Key.Q })
            {
                pending = (pending + (key == Key.E ? 1 : 7)) % 8;
                float before = world.Yaw;
                Press(key);
                int frames = 0;
                while (world.HeadingStep != pending && frames++ < 6) yield return null;
                Check(world.HeadingStep == pending, "Hardware binding lost " + key);
                Check(AngleError(world.Yaw, before) < 44, "Instant camera cut on " + key);
                Press();
                yield return null;
                yield return null;
            }
            for (int i = 0; i < 120; i++) world.AdvanceView(1f / 60);
            Check(AngleError(world.Yaw, baseYaw) < .02f, "Reversing input failed to return to the start.");
            Check((world.Player.position - spawn).sqrMagnitude < .00001f, "Turning translated the player.");

            // Hold W on a real device for several updates, then restore the exact square for
            // the eight otherwise-identical visual comparisons.
            Press(Key.W);
            for (int i = 0; i < 8; i++) yield return null;
            Press();
            yield return null;
            Vector3 forward = world.ViewCamera.transform.forward;
            forward.y = 0;
            Check(Vector3.Dot(world.Player.position - spawn, forward.normalized) > .06f,
                "W did not move toward the upper half of the view.");
            world.Player.position = spawn;
            Physics.SyncTransforms();
            world.Turn(-world.HeadingStep);
            for (int i = 0; i < 180; i++) world.AdvanceView(1f / 60);
            Check(world.HeadingStep == 0 && AngleError(world.Yaw, 0) < .02f, "Cannot reach absolute north.");

            var avatar = world.Player.GetComponentInChildren<SpriteRenderer>();
            var seenFacings = new HashSet<Sprite>();
            for (int i = 0; i < 8; i++)
            {
                float startAngle = 45 * i;
                Check(AngleError(world.Yaw, startAngle) < .02f, "Missed 45-degree stop " + i);
                var bearing = world.ViewCamera.transform.forward;
                float actualCameraYaw = Mathf.Atan2(bearing.x, bearing.z) * Mathf.Rad2Deg;
                Check(AngleError(world.Yaw, actualCameraYaw) < .05f, "Camera transform disagrees with its yaw.");
                VerifyWorldGeometry();
                Check(avatar && avatar.enabled && avatar.sprite, "Missing traveller sprite at bearing " + i);
                Check(Quaternion.Angle(avatar.transform.rotation, world.ViewCamera.transform.rotation) < .025f,
                    "Traveller drawing turned edge-on at bearing " + i);
                seenFacings.Add(avatar.sprite);
                CaptureGame("street-" + i);
                foreach (var item in landmarks) CaptureLandmark(item.Key, item.Value, i);
                CaptureLandmark("BrazierStand", stand.transform, i, true);

                world.Turn(1);
                int steps = 0;
                while (Mathf.DeltaAngle(startAngle, world.Yaw) < 22.5f && steps++ < 1000)
                    world.AdvanceView(.001f);
                Check(AngleError(world.Yaw, startAngle + 22.5f) < 1.5f, "No stable intermediate sample.");
                VerifyWorldGeometry();
                CaptureGame("midturn-" + i);
                for (int j = 0; j < 120; j++) world.AdvanceView(1f / 60);
            }
            Check(world.HeadingStep == 0 && AngleError(world.Yaw, 0) < .02f, "Eight turns did not close.");
            File.WriteAllLines(Path.Combine(output, "cutouts", "pivots.tsv"), PivotRows);
            int expectedCels = (Landmarks.Length + 1) * 8;
            Check(CelCoverage.Count == expectedCels + 1, "Incomplete directional paint coverage.");
            File.WriteAllLines(Path.Combine(output, "paint-coverage.tsv"), CelCoverage);
            File.WriteAllLines(Path.Combine(output, "reprojection.tsv"), Reprojected);
            Debug.Log($"FORD_ORBIT_CELS All {expectedCels} isolated views respond to an edit of their assigned painting.");
            var externalInk = new List<string> { "landmark\t0\t45\t90\t135\t180\t225\t270\t315" };
            foreach (string house in Landmarks.Take(2))
            {
                var pixels = OutlineAdditions[house];
                Check(pixels.Max() >= 3, "No painted extension beyond the original model silhouette for " + house);
                externalInk.Add(house + "\t" + string.Join("\t", pixels));
            }
            File.WriteAllLines(Path.Combine(output, "external-ink.tsv"), externalInk);
            Check(seenFacings.Count == 8, "Traveller lost a directional pose while circling.");
            foreach (string house in Landmarks.Take(3))
            {
                var samples = inkAreas[house];
                Check(samples.Min() > .28f * samples.Max(), house + " collapses edge-on: " + string.Join(",", samples));
            }
            var counts = new List<string> {"Detail\t0\t1\t2\t3\t4\t5\t6\t7"};
            Check(DetailPixels.Count == 8, "The two buildings did not contain all eight tracked decorations.");
            foreach (var pair in DetailPixels)
            {
                counts.Add(pair.Key + "\t" + string.Join("\t", pair.Value));
                Check(pair.Value.Max() > 18, pair.Key + " never appears on screen.");
                if (pair.Key.EndsWith("chimney"))
                    Check(pair.Value.Min() > 8, pair.Key + " disappears at one bearing.");
                else if (pair.Key.EndsWith("door") || pair.Key.EndsWith("window") || pair.Key.EndsWith("shutter"))
                    Check(pair.Value.Min() < pair.Value.Max() * .12f, "Far wall fails to occlude " + pair.Key);
            }
            File.WriteAllLines(Path.Combine(output, "decor-visibility.tsv"), counts);
            Debug.Log("FORD_ORBIT_ANGLES 8 stops, 8 mid-turn views; fixed " + fixedTransforms.Count + " transforms.");
            var lightCheck = ExerciseTorches(spawn);
            while (lightCheck.MoveNext()) yield return null;
            if (Array.IndexOf(Environment.GetCommandLineArgs(), "-fordOrbitTour") >= 0)
            {
                var tour = RecordTour(initial, spawn);
                while (tour.MoveNext()) yield return null;
            }

            // Probe the same line from the starting square into the well on every bearing.
            // A rotating collision footprint tends to pass a single-angle test.
            Check(FordOrbitLandscape.CanWalk(11.8f, -1.5f) && !FordOrbitLandscape.CanWalk(12, 1.5f), "Bridge/river passage disagrees with the map.");
            var contacts = new List<Vector3>();
            var wellApproach = new Vector3(0, world.Surface(0, -2.7f), -2.7f);
            for (int i = 0; i < 8; i++)
            {
                world.Player.position = wellApproach;
                Physics.SyncTransforms();
                Vector3 right = world.ViewCamera.transform.right;
                Vector3 ahead = world.ViewCamera.transform.forward;
                ahead.y = 0;
                var input = new Vector2(right.normalized.x, ahead.normalized.x).normalized;
                for (int j = 0; j < 120; j++) world.Walk(input, 1f / 60);
                Vector3 stop = world.Player.position;
                Check(stop.x > wellApproach.x + .3f && stop.x < 2.39f && Mathf.Abs(stop.z - wellApproach.z) < .12f,
                    "Walk through the well did not stop on its near side at angle " + i + ": " + stop);
                if (contacts.Count > 0)
                    Check(Vector3.Distance(stop, contacts[0]) < .05f, "Well collision changed with the camera.");
                contacts.Add(stop);
                world.Turn(1);
                for (int j = 0; j < 120; j++) world.AdvanceView(1f / 60);
            }
            Debug.Log("FORD_ORBIT_COLLISION 8 coinciding contacts at " + contacts[0] + "; bridge open, river closed.");
            long streetInk = SamplePlayerDepth(-3.8f, 1.55f, "player-before-inn");
            long hiddenInk = SamplePlayerDepth(-3.8f, 5.57f, "player-behind-inn");
            Check(streetInk > 400 && hiddenInk < streetInk * .85f,
                "The inn failed to obscure the character: front=" + streetInk + " back=" + hiddenInk);
            Debug.Log("FORD_ORBIT_OCCLUSION front=" + streetInk + ", behind roof=" + hiddenInk);
            foreach (int bearing in new[] { 0,3 })
            {
                world.Turn(bearing - world.HeadingStep);
                for (int i = 0; i < 120; i++) world.AdvanceView(1f / 60);
                Vector3 right = world.ViewCamera.transform.right;
                Vector3 ahead = world.ViewCamera.transform.forward;
                ahead.y = 0;
                var east = new Vector2(right.normalized.x, ahead.normalized.x).normalized;
                foreach (bool overBridge in new[] { true, false })
                {
                    float z = overBridge ? -1.5f : 1.5f;
                    world.Player.position = new Vector3(8.2f, world.Surface(8.2f,z), z);
                    for (int i = 0; i < 152; i++)
                    {
                        world.Walk(east, 1f / 60);
                        var at = world.Player.position;
                        Check(FordOrbitLandscape.CanWalk(at.x, at.z) && Mathf.Abs(at.y - world.Surface(at.x, at.z)) < .015f,
                            "Character fell through the bridge or entered the stream.");
                    }
                    float x = world.Player.position.x;
                    Check(overBridge ? x > 15.4f : x > 9 && x < 11.3f, "Unexpected river contact at " + world.Player.position);
                }
            }
            Debug.Log("FORD_ORBIT_RIVER walked across deck and stopped at open water at 0 and 135 degrees.");

            mouse = InputSystem.AddDevice<Mouse>();
            mouse.MakeCurrent();
            foreach (int direction in new[] { 1, -1 })
            {
                for (int i = 0; i < 15; i++)
                {
                    InputSystem.QueueStateEvent(mouse, new MouseState { scroll = new Vector2(0, direction*120) });
                    yield return null;
                    InputSystem.QueueStateEvent(mouse, new MouseState());
                    yield return null;
                }
                for (int i = 0; i < 180; i++) world.AdvanceView(1f / 60);
                float pitch = world.ViewCamera.transform.eulerAngles.x;
                Check(AngleError(pitch, direction > 0 ? 30 : 60) < .2f, "Zoom/pitch limit disagrees with wheel input: " + pitch);
                CaptureGame(direction > 0 ? "near-zoom" : "far-zoom");
            }
            Debug.Log("FORD_ORBIT_ZOOM near/far limits via wheel input.");
        }

        static void VerifyWorldGeometry()
        {
            foreach (var pair in fixedTransforms)
            {
                Check(pair.Key, "A landmark or collision anchor disappeared.");
                var current = pair.Key.localToWorldMatrix;
                for (int k = 0; k < 16; k++)
                    Check(Mathf.Abs(current[k] - pair.Value[k]) < .001f, pair.Key.name + " drifted when the camera rotated.");
            }
            foreach (var pair in landmarks)
            {
                foreach (var mesh in pair.Value.GetComponentsInChildren<MeshFilter>())
                    Check(mesh.sharedMesh && mesh.sharedMesh.vertexCount > 0, "Empty geometry under " + pair.Key);
                foreach (var renderer in pair.Value.GetComponentsInChildren<Renderer>())
                    foreach (var mat in renderer.sharedMaterials)
                        Check(mat && mat.shader && mat.shader.isSupported && mat.shader.name != "Hidden/InternalErrorShader",
                            "Missing or unsupported material on " + renderer.name);
            }
            var avatar = world.Player.GetComponentsInChildren<Renderer>().Where(r => r.enabled).ToArray();
            Check(avatar.Length > 0, "Avatar has no visible drawing.");
            Check(avatar.Any(r => r.bounds.size.y > .15f && r.bounds.size.sqrMagnitude > .25f),
                "Avatar collapsed under camera rotation.");
        }

        static void CheckDisplayPixels(int width, int height)
        {
            world.PixelView.Resize(width, height);
            var native = world.ViewCamera.targetTexture;
            Check(native && native.filterMode == FilterMode.Point && native.antiAliasing == 1,
                "World did not render to a point-sampled, non-MSAA pixel canvas.");
            int scale = Mathf.CeilToInt((float)width / native.width);
            Check(scale >= 2 && (width + scale - 1) / scale == native.width &&
                  (height + scale - 1) / scale == native.height,
                $"Non-integer display scale at {width}x{height}: source {native.width}x{native.height}.");
            var frame = ReadGame(width, height);
            try
            {
                Check(frame.width == width && frame.height == height, "Presenter returned the wrong display resolution.");
                var pixels = frame.GetPixels32();
                var xEdges = new int[scale];
                var yEdges = new int[scale];
                for (int y = 0; y < height; y++)
                for (int x = 0; x < width; x++)
                {
                    int i = y * width + x;
                    if (x > 0 && !pixels[i].Equals(pixels[i-1])) xEdges[x % scale]++;
                    if (y > 0 && !pixels[i].Equals(pixels[i-width])) yEdges[y % scale]++;
                }
                // An odd-sized window may clip a partial pixel on an edge. All colour
                // changes in the interior must still share one grid phase on each axis.
                Check(xEdges.Max() > width && yEdges.Max() > height &&
                      xEdges.Sum() == xEdges.Max() && yEdges.Sum() == yEdges.Max(),
                    $"Display broke the shared {scale}x pixel grid at {width}x{height}: X={string.Join(",",xEdges)}, Y={string.Join(",",yEdges)}.");
                Debug.Log($"FORD_ORBIT_PIXELS {native.width}x{native.height} -> {width}x{height} at {scale}x, zero blended subpixels.");
            }
            finally { UnityEngine.Object.DestroyImmediate(frame); }
        }

        static IEnumerator ExerciseTorches(Vector3 spawn)
        {
            var fires = world.Root.GetComponentInChildren<FordOrbitTorches>();
            Check(fires && fires.Count >= 3, "Missing street, inn, or bridge torch.");
            var previous = Enumerable.Range(0, fires.Count).Select(fires.IsLit).ToArray();
            Check(previous[1], "Inn torch should be alight at dusk.");
            var rows = new List<string> { "bearing\tsurface\tsamples\tmeanRedDelta\tmeanBlueDelta" };
            var inn = landmarks["Wayfarers Inn"];
            world.Player.position = new Vector3(-2.05f, world.Surface(-2.05f, 1.20f), 1.20f);
            Physics.SyncTransforms();
            foreach (int bearing in new[] { 0, 1 })
            {
                world.Turn(bearing - world.HeadingStep);
                for (int i = 0; i < 180; i++) world.AdvanceView(1f / 60);
                yield return null;
                Check(fires.NearestIndex == 1, "F beside the inn selected another torch.");
                var lit = ReadGame();
                Texture2D unlit = null;
                try
                {
                    Press(Key.F);
                    for (int i = 0; i < 6 && fires.IsLit(1); i++) yield return null;
                    Check(!fires.IsLit(1), "F did not extinguish the inn torch.");
                    Press();
                    yield return null;
                    unlit = ReadGame();
                    File.WriteAllBytes(Path.Combine(output, $"torch-{bearing}-lit.png"), lit.EncodeToPNG());
                    File.WriteAllBytes(Path.Combine(output, $"torch-{bearing}-unlit.png"), unlit.EncodeToPNG());
                    // Sample only the lower log wall, below the inn's luminous window.
                    MeasureWarmth(lit, unlit, bearing, "wall", (u, v) =>
                        inn.TransformPoint(new Vector3(Mathf.Lerp(.64f, 1.50f, u), Mathf.Lerp(.38f, .66f, v), -1.36f)), rows);
                    MeasureWarmth(lit, unlit, bearing, "ground", (u, v) =>
                    {
                        float x = Mathf.Lerp(-3.28f, -2.94f, u), z = Mathf.Lerp(.61f, .95f, v);
                        return new Vector3(x, world.Surface(x, z), z);
                    }, rows);
                }
                finally
                {
                    UnityEngine.Object.DestroyImmediate(lit);
                    if (unlit) UnityEngine.Object.DestroyImmediate(unlit);
                }
                Press(Key.F);
                for (int i = 0; i < 6 && !fires.IsLit(1); i++) yield return null;
                Press();
                yield return null;
                Check(fires.IsLit(1), "F did not relight the same torch.");
            }
            world.Player.position = new Vector3(0, world.Surface(0, -6), -6);
            yield return null;
            Check(fires.NearestIndex == -1, "Torch prompt remains active outside the interaction radius.");
            Press(Key.F);
            for (int i = 0; i < 3; i++) yield return null;
            Press();
            yield return null;
            Check(previous.SequenceEqual(Enumerable.Range(0, fires.Count).Select(fires.IsLit)),
                "Distant keypress changed a torch or nearby presses changed an unrelated torch.");
            world.Player.position = spawn;
            Physics.SyncTransforms();
            world.Turn(-world.HeadingStep);
            for (int i = 0; i < 180; i++) world.AdvanceView(1f / 60);
            File.WriteAllLines(Path.Combine(output, "torch-surfaces.tsv"), rows);
            Debug.Log("FORD_ORBIT_TORCHES F toggled the inn torch; warm spill on wall and ground at 0 and 45 degrees.");
        }

        static void MeasureWarmth(Texture2D lit, Texture2D unlit, int bearing, string surface,
            Func<float, float, Vector3> position, List<string> rows)
        {
            // World positions on each surface keep the test on the same paint when the camera turns.
            var sites = new HashSet<int>();
            for (int j = 0; j <= 8; j++)
            for (int i = 0; i <= 16; i++)
            {
                Vector3 point = world.ViewCamera.WorldToViewportPoint(position(i / 16f, j / 8f));
                Check(point.z > 0 && point.x > 0 && point.x < 1 && point.y > 0 && point.y < 1, "Light sample outside the camera.");
                int x = Mathf.FloorToInt(point.x * lit.width), y = Mathf.FloorToInt(point.y * lit.height);
                sites.Add(y * lit.width + x);
            }
            var a = lit.GetPixels32();
            var b = unlit.GetPixels32();
            float red = sites.Average(i => (float)a[i].r - b[i].r);
            float blue = sites.Average(i => (float)a[i].b - b[i].b);
            rows.Add(FormattableString.Invariant($"{bearing * 45}\t{surface}\t{sites.Count}\t{red:F2}\t{blue:F2}"));
            Debug.Log($"FORD_ORBIT_LIGHT_SAMPLE {surface} {bearing * 45}° red={red:F2}, blue={blue:F2} in {sites.Count} sites.");
            Check(sites.Count >= 12 && red > 1 && red > blue + 1,
                $"No measurable warm light on the {surface} at {bearing * 45}° (red={red:F2}, blue={blue:F2}).");
        }

        static IEnumerator RecordTour(int initial, Vector3 spawn)
        {
            Directory.CreateDirectory(Path.Combine(output, "tour"));
            var bearings = new List<string> { "frame\tyaw" };
            int n = 0;
            void Record()
            {
                CaptureGame(Path.Combine("tour", n.ToString("D3")));
                bearings.Add(FormattableString.Invariant($"{n++}\t{world.Yaw:F3}"));
            }
            Time.captureDeltaTime = 1f / 30;
            world.Turn(initial - world.HeadingStep);
            for (int i = 0; i < 120; i++) world.AdvanceView(1f / 60);
            world.Walk(Vector2.down, .02f);
            world.Player.position = spawn;
            world.Walk(Vector2.zero,0);
            for (int i = 0; i < 6; i++) { yield return null; Record(); }
            for (int step = 1; step <= 8; step++)
            {
                int target = (initial + step) % 8;
                Press(Key.E);
                for (int i = 0; i < 3 && world.HeadingStep != target; i++) { yield return null; Record(); }
                Check(world.HeadingStep == target, "Lost recorded keypress during turn " + step);
                Press();
                for (int i = 0; i < 60 && AngleError(world.Yaw, 45 * target) > .01f; i++) { yield return null; Record(); }
                Check(AngleError(world.Yaw, 45 * target) < .02f, "Recorded turn never settled.");
                for (int i = 0; i < 4; i++) { yield return null; Record(); }
            }
            File.WriteAllLines(Path.Combine(output,"tour","frames.tsv"), bearings);
            Time.captureDeltaTime = 1f / 60;
            world.Turn(-world.HeadingStep);
            for (int i = 0; i < 120; i++) world.AdvanceView(1f / 60);
            Debug.Log("FORD_ORBIT_TOUR " + n + " game frames, 8 keyboard turns.");
        }

        static void CaptureGame(string filename, int width=768, int height=432)
        {
            var image = ReadGame(width,height);
            File.WriteAllBytes(Path.Combine(output, filename + ".png"), image.EncodeToPNG());
            UnityEngine.Object.DestroyImmediate(image);
        }

        static Texture2D ReadGame(int width=768, int height=432)
        {
            return world.PixelView.Capture(width, height);
        }

        static long SamplePlayerDepth(float x, float z, string filename)
        {
            world.Player.position = new Vector3(x, world.Surface(x,z), z);
            Physics.SyncTransforms();
            for (int i = 0; i < 180; i++) world.AdvanceView(1f / 60);
            var normal = ReadGame();
            File.WriteAllBytes(Path.Combine(output, filename + ".png"), normal.EncodeToPNG());
            var visible = world.Player.GetComponentsInChildren<Renderer>().Where(r => r.enabled).ToArray();
            Texture2D absent = null;
            try
            {
                foreach (var r in visible) r.enabled = false;
                absent = ReadGame();
                Color32[] a = normal.GetPixels32(), b = absent.GetPixels32();
                long difference = 0;
                for (int i = 0; i < a.Length; i++)
                    difference += Math.Abs(a[i].r-b[i].r) + Math.Abs(a[i].g-b[i].g) + Math.Abs(a[i].b-b[i].b);
                return difference;
            }
            finally
            {
                foreach (var r in visible) r.enabled = true;
                UnityEngine.Object.DestroyImmediate(normal);
                if (absent) UnityEngine.Object.DestroyImmediate(absent);
            }
        }

        static void CaptureLandmark(string name, Transform group, int index, bool localStand = false)
        {
            // Render the real textured meshes in isolation. A camera-fitting AABB is never
            // evidence that the thin side or rear actually contains drawn pixels.
            var renderers = group.GetComponentsInChildren<Renderer>()
                .Where(r => r.enabled && (!localStand || r is MeshRenderer)).ToArray();
            Check(renderers.Length > 0, name + " has no renderers");
            Bounds bounds = renderers[0].bounds;
            foreach (var r in renderers) bounds.Encapsulate(r.bounds);
            var objects = renderers.Select(r => r.gameObject).Distinct().ToArray();
            var layers = objects.Select(o => o.layer).ToArray();
            var go = new GameObject("Proof camera");
            var camera = go.AddComponent<Camera>();
            camera.enabled = false;
            var rt = RenderTexture.GetTemporary(320, 260, 24);
            Texture2D image = null;
            try
            {
                foreach (var item in objects) item.layer = ProofLayer;
                camera.clearFlags = CameraClearFlags.SolidColor;
                camera.backgroundColor = new Color(1, 0, 1, 1);
                camera.cullingMask = 1 << ProofLayer;
                camera.orthographic = true;
                camera.allowHDR = false;
                camera.allowMSAA = false;
                float extent = bounds.extents.magnitude;
                camera.orthographicSize = extent * 1.03f;
                float localYaw = localStand ? group.eulerAngles.y : 0;
                camera.transform.rotation = Quaternion.AngleAxis(localYaw, Vector3.up) * world.ViewCamera.transform.rotation;
                camera.transform.position = bounds.center - camera.transform.forward * (3 * extent + 1);
                camera.nearClipPlane = .03f;
                camera.farClipPlane = 6 * extent + 4;
                camera.targetTexture = rt;
                image = ReadCamera(camera);
                Color32[] pixels = image.GetPixels32();
                CheckDirectionalPaint(name, camera, renderers, pixels, index);
                CheckReprojection(name, camera, renderers[0].sharedMaterial, bounds.center, index, localYaw);
                if (name == "Wayfarers Inn" || name == "Dyers House")
                {
                    CheckDecorDepth(camera, renderers, pixels, index);
                    CheckAddedSilhouette(name, camera, renderers, pixels, index);
                }
                Color32 background = pixels[0];
                var cutoutPixels = new Color32[pixels.Length];
                int filled = 0;
                for (int p = 0; p < pixels.Length; p++)
                {
                    var c = pixels[p];
                    bool clear = Math.Abs(c.r - background.r) < 5 &&
                        Math.Abs(c.g - background.g) < 5 && Math.Abs(c.b - background.b) < 5;
                    if (clear) pixels[p] = new Color32(40, 36, 38, 255);
                    else
                    {
                        cutoutPixels[p] = new Color32(c.r,c.g,c.b,255);
                        filled++;
                        Check(!(c.r > 225 && c.g < 35 && c.b > 225), "Visible error material on " + name);
                    }
                }
                Check(filled > pixels.Length * .004f, name + " disappears at stop " + index);
                if (!localStand) inkAreas[name].Add(filled);
                image.SetPixels32(pixels);
                image.Apply();
                File.WriteAllBytes(Path.Combine(output, name.Replace(' ', '-') + "-" + index + ".png"), image.EncodeToPNG());
                var cutout = new Texture2D(image.width, image.height, TextureFormat.RGBA32, false);
                cutout.SetPixels32(cutoutPixels);
                cutout.Apply();
                string basename = name.Replace(' ', '-');
                File.WriteAllBytes(Path.Combine(output, "cutouts", basename + "-" + index + ".png"), cutout.EncodeToPNG());
                UnityEngine.Object.DestroyImmediate(cutout);
                Vector3 foot = group.position;
                if (name == "Reeve's bridge")
                    foot = new Vector3(bounds.center.x, world.Surface(bounds.center.x, bounds.center.z), bounds.center.z);
                Vector3 pivot = camera.WorldToViewportPoint(foot);
                if (!localStand)
                    PivotRows.Add(FormattableString.Invariant($"{basename}\t{index * 45}\t{pivot.x * image.width:F4}\t{(1 - pivot.y) * image.height:F4}\t{image.height / (2 * camera.orthographicSize):F4}"));
            }
            finally
            {
                for (int i = 0; i < objects.Length; i++) objects[i].layer = layers[i];
                camera.targetTexture = null;
                RenderTexture.ReleaseTemporary(rt);
                if (image) UnityEngine.Object.DestroyImmediate(image);
                UnityEngine.Object.DestroyImmediate(go);
            }
        }

        static void CheckAddedSilhouette(string name, Camera camera, Renderer[] renderers, Color32[] withPaint, int index)
        {
            var rim = renderers.Where(r => r.name == "Paint beyond the silhouette").ToArray();
            Check(rim.Length > 0, name + " is missing its exterior cel strokes.");
            Texture2D without = null;
            try
            {
                foreach (var part in rim) part.enabled = false;
                without = ReadCamera(camera);
                var physical = without.GetPixels32();
                int outside = 0;
                for (int p = 0; p < withPaint.Length; p++)
                    if (physical[p].Equals(physical[0]) && !withPaint[p].Equals(withPaint[0])) outside++;
                if (!OutlineAdditions.TryGetValue(name, out var counts))
                    OutlineAdditions[name] = counts = new int[8];
                counts[index] = outside;
            }
            finally
            {
                foreach (var part in rim) part.enabled = true;
                if (without) UnityEngine.Object.DestroyImmediate(without);
            }
        }

        // Change only the active Aseprite frame on the actual scene material. An unchanged
        // mesh, the wrong heading, or a sheet used just for a few details fails this check.
        static void CheckDirectionalPaint(string name, Camera camera, Renderer[] renderers, Color32[] baseline, int bearing)
        {
            var materials = renderers.SelectMany(r => r.sharedMaterials).Distinct().ToArray();
            Check(materials.Length == 1 && materials[0].shader.name == "Actor/FordOrbit/Painted Cels",
                name + " is not drawn entirely with the directional paintings.");
            var material = materials[0];
            var source = material.GetTexture("_MainTex") as Texture2D;
            Check(source && source.filterMode == FilterMode.Point, name + " lacks a point-sampled cel sheet.");
            var probe = new Texture2D(2, 2, TextureFormat.RGBA32, false);
            Texture2D marked = null;
            try
            {
                Check(probe.LoadImage(File.ReadAllBytes(AssetDatabase.GetAssetPath(source))),
                    "Could not read an editable cel from " + name);
                probe.filterMode = FilterMode.Point;
                probe.wrapMode = TextureWrapMode.Clamp;
                Check(probe.width % 4 == 0 && probe.height % 2 == 0, name + " has an incomplete 4×2 sheet.");
                int w = probe.width / 4, h = probe.height / 2;
                int x0 = bearing % 4 * w, y0 = (1 - bearing / 4) * h;
                var paint = probe.GetPixels32();
                for (int y = y0; y < y0 + h; y++)
                for (int x = x0; x < x0 + w; x++)
                {
                    int p = y * probe.width + x;
                    paint[p] = new Color32(23, 240, 67, paint[p].a);
                }
                probe.SetPixels32(paint);
                probe.Apply();
                material.SetTexture("_MainTex", probe);
                marked = ReadCamera(camera);
                var ink = marked.GetPixels32();
                int surface = 0, changed = 0;
                for (int p = 0; p < ink.Length; p++)
                {
                    if (baseline[p].Equals(baseline[0])) continue;
                    surface++;
                    if (ink[p].g > ink[p].r + 25 && ink[p].g > ink[p].b + 25 &&
                        ink[p].g - ink[p].r > baseline[p].g - baseline[p].r + 25) changed++;
                }
                float ratio = (float)changed / Mathf.Max(1, surface);
                CelCoverage.Add(FormattableString.Invariant($"{name}\t{bearing*45}\t{changed}\t{surface}\t{ratio:F4}"));
                if (ratio <= .55f)
                    File.WriteAllBytes(Path.Combine(output, $"cel-source-{name}-{bearing*45}.png"), marked.EncodeToPNG());
                Check(ratio > .55f,
                    $"Editing {name} at {bearing*45}° changed {changed}/{surface} visible pixels ({ratio:P1}).");
            }
            finally
            {
                material.SetTexture("_MainTex", source);
                if (marked) UnityEngine.Object.DestroyImmediate(marked);
                UnityEngine.Object.DestroyImmediate(probe);
            }
        }

        static void CheckReprojection(string name, Camera camera, Material material, Vector3 centre, int index, float localYaw)
        {
            Vector3 position = camera.transform.position;
            Quaternion rotation = camera.transform.rotation;
            float distance = Vector3.Distance(position, centre);
            float previous = material.GetFloat("_CoverageProof");
            try
            {
                material.SetFloat("_CoverageProof", 1);
                void Sample(float yaw, float pitch)
                {
                    var angle = Quaternion.Euler(pitch,yaw+localYaw,0);
                    camera.transform.SetPositionAndRotation(centre + angle*(Vector3.back*distance),angle);
                    var image = ReadCamera(camera);
                    try
                    {
                        int paint = 0, underpaint = 0;
                        foreach (var c in image.GetPixels32())
                        {
                            if (c.g > 165 && c.r < 60 && c.b < 60) paint++;
                            if (c.r > 165 && c.g < 60 && c.b < 60) underpaint++;
                        }
                        Reprojected.Add(FormattableString.Invariant($"{name}\t{yaw}\t{pitch}\t{paint}\t{underpaint}"));
                        if (paint <= 100 || paint <= 3 * underpaint)
                            File.WriteAllBytes(Path.Combine(output, $"cel-projection-{name}-{index}-{pitch}.png"), image.EncodeToPNG());
                        Check(paint > 100 && paint > 3*underpaint,
                            $"Unpainted surfaces at {name} {yaw}°/{pitch}°: {paint} painted, {underpaint} underpaint.");
                    }
                    finally { UnityEngine.Object.DestroyImmediate(image); }
                }
                Sample(index*45, 43);
                Sample(index*45 + 22.5f, 43);
                // The limits reveal undersides beneath the roof and bridge rails.
                if (index == 1 || index == 5)
                {
                    Sample(index*45+22.5f, 30);
                    Sample(index*45+22.5f, 60);
                }
            }
            finally
            {
                material.SetFloat("_CoverageProof", previous);
                camera.transform.SetPositionAndRotation(position,rotation);
            }
        }

        // Compare the *final colour buffer* with and without a feature. Hidden polygons
        // contribute no pixels, even though their renderer and material remain valid.
        static void CheckDecorDepth(Camera camera, Renderer[] renderers, Color32[] baseline, int index)
        {
            string[] features = { "Inn door", "Inn sign", "Inn chimney", "Inn east window", "Inn rear shutter",
                "Dyer door", "Dyer chimney", "Dyer skeins" };
            foreach (var part in renderers)
            {
                if (Array.IndexOf(features, part.name) < 0) continue;
                part.enabled = false;
                Texture2D without = null;
                try
                {
                    without = ReadCamera(camera);
                    Color32[] other = without.GetPixels32();
                    int changed = 0;
                    for (int i = 0; i < baseline.Length; i++)
                    {
                        var a = baseline[i]; var b = other[i];
                        if (Math.Abs(a.r-b.r) + Math.Abs(a.g-b.g) + Math.Abs(a.b-b.b) > 12) changed++;
                    }
                    if (!DetailPixels.TryGetValue(part.name, out var values))
                        DetailPixels.Add(part.name, values = new int[8]);
                    values[index] = changed;
                }
                finally
                {
                    part.enabled = true;
                    if (without) UnityEngine.Object.DestroyImmediate(without);
                }
            }
        }

        static Texture2D ReadCamera(Camera camera)
        {
            var last = RenderTexture.active;
            try
            {
                camera.Render();
                var rt = camera.targetTexture;
                RenderTexture.active = rt;
                var image = new Texture2D(rt.width, rt.height, TextureFormat.RGB24, false);
                image.ReadPixels(new Rect(0, 0, rt.width, rt.height), 0, 0);
                image.Apply();
                return image;
            }
            finally { RenderTexture.active = last; }
        }
    }
}
