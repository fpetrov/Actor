using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation.FordOrbit
{
    /// <summary>The XZ map, actor and collision footprints stay in world space throughout an orbit.</summary>
    public sealed class FordOrbitWorld : MonoBehaviour
    {
        public Transform Root { get; private set; }
        public Transform Player { get; private set; }
        public Camera ViewCamera { get; private set; }
        public FordOrbitPixelView PixelView { get; private set; }
        public FordOrbitCels Cels { get; private set; }
        public int HeadingStep => (Mathf.RoundToInt(targetYaw / 45f) % 8 + 8) % 8;
        public float Yaw => Mathf.Repeat(yaw, 360f);

        const float WalkSpeed = 2.9f;
        const float BodyRadius = .205f;
        const float NearDistance = 8f;
        const float FarDistance = 22f;
        const float DefaultDistance = 17.2f;
        readonly List<Transform> billboards = new();
        readonly Collider[] contacts = new Collider[16];
        readonly Sprite[,] poses = new Sprite[8, 10];
        [SerializeField, HideInInspector] Transform generated;
        SpriteRenderer traveller, hiddenRim;
        Transform footShadow;
        FordOrbitTorches torches;
        Material travellerInk, hiddenInk, shadowInk;
        Vector3 focus, facing = Vector3.back;
        float yaw = 45, targetYaw = 45, zoom = DefaultDistance, targetZoom = DefaultDistance;
        float stride, idle, heldSince;
        int heldTurn;
        bool moving;

        public float Surface(float x, float z) => FordOrbitLandscape.Surface(x, z);

        public BoxCollider PlaceSolidBox(string title, Vector3 worldCenter, Vector3 size, float yawDegrees = 0)
        {
            var block = new GameObject(title);
            block.transform.SetParent(Root, false);
            block.transform.SetPositionAndRotation(worldCenter, Quaternion.Euler(0, yawDegrees, 0));
            var collider = block.AddComponent<BoxCollider>();
            collider.size = size;
            return collider;
        }

        public void FaceCamera(Transform card) => billboards.Add(card);

        void OnEnable()
        {
            if (!Application.isPlaying) return;
            if (generated)
            {
                generated.gameObject.SetActive(false);
                Destroy(generated.gameObject);
            }
            generated = new GameObject("Ford hamlet").transform;
            generated.SetParent(transform, false);
            Root = generated;

            ViewCamera = new GameObject("Orbit camera").AddComponent<Camera>();
            ViewCamera.transform.SetParent(Root, false);
            ViewCamera.tag = "MainCamera";
            ViewCamera.clearFlags = CameraClearFlags.SolidColor;
            ViewCamera.backgroundColor = new Color32(53, 54, 62, 255);
            ViewCamera.fieldOfView = 35;
            ViewCamera.nearClipPlane = .14f;
            ViewCamera.farClipPlane = 120;
            ViewCamera.allowHDR = false;
            ViewCamera.allowMSAA = false;
            ViewCamera.gameObject.AddComponent<AudioListener>();
            PixelView = Root.gameObject.AddComponent<FordOrbitPixelView>();
            PixelView.Initialize(ViewCamera);

            var sun = new GameObject("Late afternoon sun").AddComponent<Light>();
            sun.transform.SetParent(Root, false);
            sun.type = LightType.Directional;
            sun.transform.rotation = Quaternion.LookRotation(new Vector3(.48f, -.88f, .32f));
            sun.color = new Color32(255, 227, 190, 255);
            sun.intensity = 1;
            sun.shadows = LightShadows.Soft;
            sun.shadowStrength = .42f;

            FordOrbitLandscape.Populate(this);
            FordOrbitBuildings.Populate(this);
            FordOrbitChimneys.Place(this);
            torches = FordOrbitTorches.Place(this);
            Cels = Root.gameObject.AddComponent<FordOrbitCels>();
            Cels.Initialize(this);
            if (Cels.Count > 0) torches.UseStandDrawings();
            Physics.SyncTransforms();
            CreateTraveller();
            focus = FocusTarget;
            AdvanceView(0);
        }

        void CreateTraveller()
        {
            Player = new GameObject("Lamplighter").transform;
            Player.SetParent(Root, false);
            Player.position = new Vector3(0, Surface(0, -.55f), -.55f);
            traveller = new GameObject("Walking figure").AddComponent<SpriteRenderer>();
            traveller.transform.SetParent(Player, false);
            traveller.transform.localPosition = Vector3.up * .025f;
            FaceCamera(traveller.transform);
            travellerInk = new Material(Resources.Load<Shader>("FordOrbit/TravellerInk"));
            traveller.sharedMaterial = travellerInk;
            var outline = new GameObject("Hidden coat edge");
            outline.transform.SetParent(traveller.transform, false);
            hiddenRim = outline.AddComponent<SpriteRenderer>();
            hiddenInk = new Material(Resources.Load<Shader>("FordOrbit/HiddenTraveller"));
            hiddenRim.sharedMaterial = hiddenInk;
            var sheet = Resources.Load<Texture2D>("FordOrbit/Traveller");
            for (int direction = 0; direction < 8; direction++)
                for (int frame = 0; frame < 10; frame++)
                {
                    var rect = new Rect(frame * 40, (7 - direction) * 48, 40, 48);
                    var sprite = Sprite.Create(sheet, rect, new Vector2(.5f, 7f / 48), 26, 0, SpriteMeshType.FullRect);
                    sprite.name = $"Lamplighter {direction}:{frame}";
                    poses[direction, frame] = sprite;
                }

            var shadow = GameObject.CreatePrimitive(PrimitiveType.Quad);
            shadow.name = "Lamplighter ground shadow";
            var unwantedCollider = shadow.GetComponent<Collider>();
            unwantedCollider.enabled = false;
            Destroy(unwantedCollider);
            footShadow = shadow.transform;
            footShadow.SetParent(Player, false);
            footShadow.rotation = Quaternion.Euler(90, 0, 0);
            footShadow.localScale = new Vector3(.95f, .59f, 1);
            shadowInk = new Material(Resources.Load<Shader>("FordOrbit/FootShadow"));
            shadow.GetComponent<MeshRenderer>().sharedMaterial = shadowInk;
            DrawTraveller();
        }

        public void Turn(int steps)
        {
            // Accumulate against the requested bearing. Tapping twice during one sweep always
            // covers two stops; crossing north or reversing never resets the current pose.
            targetYaw += steps * 45f;
        }

        void Update()
        {
            var keys = Keyboard.current;
            Vector2 input = default;
            if (keys != null)
            {
                int direction = (keys.eKey.isPressed ? 1 : 0) - (keys.qKey.isPressed ? 1 : 0);
                int pressed = (keys.eKey.wasPressedThisFrame ? 1 : 0) - (keys.qKey.wasPressedThisFrame ? 1 : 0);
                if (pressed != 0)
                {
                    Turn(pressed);
                    heldSince = Time.unscaledTime;
                }
                else if (direction != 0 && direction == heldTurn && Time.unscaledTime - heldSince >= .26f)
                {
                    Turn(direction);
                    heldSince = Time.unscaledTime;
                }
                heldTurn = direction;
                input.x = (keys.dKey.isPressed || keys.rightArrowKey.isPressed ? 1 : 0) - (keys.aKey.isPressed || keys.leftArrowKey.isPressed ? 1 : 0);
                input.y = (keys.wKey.isPressed || keys.upArrowKey.isPressed ? 1 : 0) - (keys.sKey.isPressed || keys.downArrowKey.isPressed ? 1 : 0);
            }
            float scroll = Mouse.current?.scroll.ReadValue().y ?? 0;
            if (scroll != 0) targetZoom = Mathf.Clamp(targetZoom - Mathf.Clamp(scroll, -1, 1) * 1.3f, NearDistance, FarDistance);

            Walk(input, Time.deltaTime);
            AdvanceView(Time.deltaTime);
        }

        Vector3 FocusTarget => Player.position + Vector3.up * .78f;

        public void AdvanceView(float dt)
        {
            float difference = targetYaw - yaw;
            // Exponential damping is framerate independent. Limit angular velocity on long
            // input bursts; the final stop is an exact 45-degree bearing.
            float angularTravel = difference * (1f - Mathf.Exp(-15f * dt));
            yaw += Mathf.Clamp(angularTravel, -250 * dt, 250 * dt);
            if (Mathf.Abs(targetYaw - yaw) < .012f)
            {
                targetYaw = Mathf.Repeat(targetYaw, 360);
                yaw = targetYaw;
            }
            zoom = Mathf.Lerp(zoom, targetZoom, 1 - Mathf.Exp(-6 * dt));
            focus = Vector3.Lerp(focus, FocusTarget, 1 - Mathf.Exp(-6 * dt));
            float pitch = zoom <= DefaultDistance
                ? Mathf.Lerp(30, 43, Mathf.InverseLerp(NearDistance, DefaultDistance, zoom))
                : Mathf.Lerp(43, 60, Mathf.InverseLerp(DefaultDistance, FarDistance, zoom));
            Quaternion view = Quaternion.Euler(pitch, yaw, 0);
            // Frame the traveller just below centre, leaving room above the street for rooflines.
            Vector3 composition = Quaternion.Euler(0, yaw, 0) * (Vector3.forward * 1.15f);
            ViewCamera.transform.SetPositionAndRotation(focus + composition + view * (Vector3.back * zoom), view);
            foreach (var card in billboards) card.rotation = view;
            DrawTraveller();
        }

        public void Walk(Vector2 screenInput, float dt)
        {
            var basis = Quaternion.Euler(0, yaw, 0);
            var input = Vector2.ClampMagnitude(screenInput, 1);
            Vector3 delta = basis * new Vector3(input.x, 0, input.y) * (WalkSpeed * Mathf.Min(dt, .16f));
            if (input.sqrMagnitude > .001f) facing = (basis * new Vector3(input.x, 0, input.y)).normalized;
            Vector3 start = Player.position;
            Vector3 at = start;
            if (delta.sqrMagnitude > .00000001f)
            {
                int steps = Mathf.CeilToInt(delta.magnitude / .075f);
                Vector3 step = delta / steps;
                for (int i = 0; i < steps; i++)
                {
                    if (TryStep(at + step, out var next, out var normal)) at = next;
                    else
                    {
                        Vector3 slide = step - normal * Mathf.Min(0, Vector3.Dot(step, normal));
                        if (normal.sqrMagnitude > .5f && TryStep(at + slide, out next, out _)) at = next;
                        else
                        {
                            if (TryStep(at + Vector3.right * step.x, out next, out _)) at = next;
                            if (TryStep(at + Vector3.forward * step.z, out next, out _)) at = next;
                        }
                    }
                }
                Player.position = at;
            }
            float travelled = Vector2.Distance(new Vector2(at.x, at.z), new Vector2(start.x, start.z));
            moving = travelled > .0001f;
            if (moving) { stride += travelled; idle = 0; }
            else { idle += dt; stride = 0; }
            DrawTraveller();
        }

        bool TryStep(Vector3 candidate, out Vector3 grounded, out Vector3 normal)
        {
            grounded = candidate;
            normal = Vector3.zero;
            if (!FordOrbitLandscape.CanWalk(candidate.x, candidate.z)) return false;
            grounded.y = Surface(candidate.x, candidate.z);
            var ankle = grounded + Vector3.up * .27f;
            int count = Physics.OverlapCapsuleNonAlloc(ankle, grounded + Vector3.up * 1.04f, BodyRadius,
                contacts, Physics.DefaultRaycastLayers, QueryTriggerInteraction.Ignore);
            for (int i = 0; i < count; i++)
            {
                if (!(contacts[i] is BoxCollider box)) continue;
                Vector3 atHeight = new Vector3(ankle.x, box.bounds.center.y, ankle.z);
                normal = atHeight - box.ClosestPoint(atHeight);
                normal.y = 0;
                normal.Normalize();
                return false;
            }
            return true;
        }

        void DrawTraveller()
        {
            Vector3 screenFacing = Quaternion.Euler(0, -yaw, 0) * facing;
            int bearing = (Mathf.RoundToInt(Mathf.Atan2(screenFacing.x, screenFacing.z) * Mathf.Rad2Deg / 45f) + 8) % 8;
            int pose = moving ? 4 + (int)(stride * 8) % 6 : (int)(idle * 3.3f) % 4;
            traveller.sprite = hiddenRim.sprite = poses[bearing, pose];
            Vector3 p = Player.position;
            // The lamplighter carries the lantern on his left hand in the authored front pose.
            Vector3 hand = p - Vector3.Cross(Vector3.up, facing).normalized * .29f + facing * .075f;
            Shader.SetGlobalVector("_FordOrbitHandLight", new Vector4(hand.x, p.y, hand.z, 1));
            footShadow.position = new Vector3(p.x + .14f, Surface(p.x + .14f, p.z + .09f) + .026f, p.z + .09f);
        }

        void OnDisable()
        {
            billboards.Clear();
            foreach (var sprite in poses) if (sprite) Destroy(sprite);
            if (travellerInk) Destroy(travellerInk);
            if (shadowInk) Destroy(shadowInk);
            if (hiddenInk) Destroy(hiddenInk);
            if (generated)
            {
                generated.gameObject.SetActive(false);
                Destroy(generated.gameObject);
                generated = null;
            }
        }

        static readonly string[] Compass = { "С", "СВ", "В", "ЮВ", "Ю", "ЮЗ", "З", "СЗ" };
        GUIStyle lettering, bearingLabel;
        void OnGUI()
        {
            if (!Application.isPlaying || Event.current.type != EventType.Repaint) return;
            if (lettering == null)
            {
                lettering = new GUIStyle(GUI.skin.label) { alignment = TextAnchor.MiddleCenter, fontSize = 13 };
                lettering.normal.textColor = new Color32(224, 210, 183, 255);
                bearingLabel = new GUIStyle(lettering) { fontStyle = FontStyle.Bold };
                bearingLabel.normal.textColor = new Color32(245, 214, 152, 255);
            }
            var previous = GUI.matrix;
            var color = GUI.color;
            float scale = Mathf.Clamp(Screen.height / 700f, .85f, 2f);
            GUI.matrix = Matrix4x4.Scale(Vector3.one * scale);
            float bottom = Screen.height / scale - 39;
            float left = 15;
            GUI.color = new Color32(32, 27, 32, 225);
            GUI.DrawTexture(new Rect(left, bottom, 122, 26), Texture2D.whiteTexture);
            GUI.color = Color.white;
            GUI.Label(new Rect(left, bottom, 38, 26), "Q  ‹", lettering);
            GUI.Label(new Rect(left + 38, bottom, 46, 26), Compass[(Mathf.RoundToInt(Yaw / 45f) + 8) % 8], bearingLabel);
            GUI.Label(new Rect(left + 84, bottom, 38, 26), "›  E", lettering);
            bool atTorch = torches && torches.NearestIndex >= 0;
            if (atTorch || Time.timeSinceLevelLoad < 18)
            {
                float hintWidth = atTorch ? 160 : 242;
                GUI.color = new Color32(32, 27, 32, 205);
                GUI.DrawTexture(new Rect(left + 128, bottom, hintWidth, 26), Texture2D.whiteTexture);
                GUI.color = Color.white;
                string hint = atTorch ? (torches.IsLit(torches.NearestIndex) ? "F  •  Погасить факел" : "F  •  Зажечь факел")
                                     : "WASD  •  ходьба     Колесо  •  масштаб";
                GUI.Label(new Rect(left + 128, bottom, hintWidth, 26), hint, lettering);
            }
            GUI.color = color;
            GUI.matrix = previous;
        }
    }
}
