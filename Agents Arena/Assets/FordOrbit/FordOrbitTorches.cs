using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.Rendering;

namespace Actor.Presentation.FordOrbit
{
    /// <summary>Places the village braziers and supplies the painted materials with the positions of real wicks and panes.</summary>
    public sealed class FordOrbitTorches : MonoBehaviour
    {
        const int Stands = 3;
        // All three local bearings use the same rostrum registration and shared Aseprite sheet.
        public const int StandPixelsPerUnit = 32, StandWidth = 32, StandHeight = 44;
        public const int StandPivotX = 16, StandPivotY = 34;
        const float Reach = 1.60f;
        const float BowlHeight = .963f;
        const int FireFrames = 12;
        readonly Vector4[] braziers = new Vector4[Stands], windows = new Vector4[8], windowNormals = new Vector4[8], lamps = new Vector4[2];
        readonly SpriteRenderer[] flames = new SpriteRenderer[Stands];
        readonly MeshRenderer[] irons = new MeshRenderer[Stands];
        readonly bool[] burning = new bool[Stands];
        readonly Sprite[] frames = new Sprite[FireFrames];
        MaterialPropertyBlock properties;
        int windowCount, lampCount;
        FordOrbitWorld world;
        Mesh ironwork;
        Material ironInk, flameInk, standPaint;
        bool placed;

        static readonly int FireId = Shader.PropertyToID("_FordOrbitBraziers");
        static readonly int WindowId = Shader.PropertyToID("_FordOrbitWindows");
        static readonly int NormalId = Shader.PropertyToID("_FordOrbitWindowNormals");
        static readonly int LampId = Shader.PropertyToID("_FordOrbitHouseLamps");
        static readonly int WindowCountId = Shader.PropertyToID("_FordOrbitWindowCount");
        static readonly int LampCountId = Shader.PropertyToID("_FordOrbitLampCount");
        static readonly int KindleId = Shader.PropertyToID("_Kindle");

        public int Count => placed ? Stands : 0;
        public bool IsLit(int index) => burning[index];
        public Vector3 Wick(int index) => flames[index].transform.position;
        public SpriteRenderer Flame(int index) => flames[index];
        public MeshRenderer StandRenderer(int index) => irons[index];

        internal void UseStandDrawings()
        {
            standPaint = FordOrbitCels.CreatePaint("BrazierStand", "Blacksmith’s tripod", StandWidth,
                StandHeight, StandPivotX, StandPivotY, StandPixelsPerUnit);
            standPaint.SetFloat("_LocalStand",1);
            foreach (var stand in irons) stand.sharedMaterial = standPaint;
        }

        public int NearestIndex
        {
            get
            {
                if (!placed || !world.Player) return -1;
                Vector3 feet = world.Player.position;
                float nearest = Reach * Reach;
                int best = -1;
                for (int i = 0; i < Stands; i++)
                {
                    Vector3 d = Wick(i) - feet;
                    float distance = d.x*d.x + d.z*d.z;
                    if (distance <= nearest) { nearest = distance; best = i; }
                }
                return best;
            }
        }

        static FordOrbitTorches For(FordOrbitWorld owner)
        {
            var lights = owner.Root.GetComponent<FordOrbitTorches>();
            if (!lights)
            {
                lights = owner.Root.gameObject.AddComponent<FordOrbitTorches>();
                lights.world = owner;
            }
            return lights;
        }

        public static void RegisterWindow(FordOrbitWorld owner, Vector3 centre, Vector3 outward, float scale)
        {
            var lights = For(owner);
            if (lights.windowCount == lights.windows.Length)
            {
                Debug.LogWarning("All orbit window light slots are occupied.",owner);
                return;
            }
            int i = lights.windowCount++;
            lights.windows[i] = new Vector4(centre.x,centre.y,centre.z,scale);
            lights.windowNormals[i] = outward;
        }

        public static void RegisterLamp(FordOrbitWorld owner, Vector3 wick)
        {
            var lights = For(owner);
            if (lights.lampCount == lights.lamps.Length)
            {
                Debug.LogWarning("All orbit house lantern light slots are occupied.",owner);
                return;
            }
            lights.lamps[lights.lampCount++] = wick;
        }

        public static FordOrbitTorches Place(FordOrbitWorld owner)
        {
            var lights = For(owner);
            lights.Build();
            return lights;
        }

        void Build()
        {
            if (placed) return;
            properties = new MaterialPropertyBlock();
            Shader ink = Resources.Load<Shader>("FordOrbit/BrazierInk");
            ironInk = new Material(ink) { name = "Riveted oil bowls" };
            flameInk = new Material(ink) { name = "Wicks and drifting embers" };
            flameInk.SetFloat("_IsFlame",1f);
            Texture2D sheet = Resources.Load<Texture2D>("FordOrbit/BrazierFlame");
            for (int i = 0; i < FireFrames; i++)
                frames[i] = Sprite.Create(sheet,new Rect(i*32,0,32,20),new Vector2(16.5f/32,0),26,0,SpriteMeshType.FullRect);
            ironwork = BrazierMesh();
            Stand(0,"Crossroads",1.32f,-.77f,17,true);
            Stand(1,"Inn forecourt",-2.66f,1.39f,48,true);
            Stand(2,"Bridge approach",8.45f,-2.90f,96,false);
            placed = true;
            PublishLights();
        }

        void OnEnable()
        {
            if (placed) PublishLights();
        }

        void PublishLights()
        {
            Shader.SetGlobalVectorArray(WindowId,windows);
            Shader.SetGlobalVectorArray(NormalId,windowNormals);
            Shader.SetGlobalVectorArray(LampId,lamps);
            Shader.SetGlobalInteger(WindowCountId,windowCount);
            Shader.SetGlobalInteger(LampCountId,lampCount);
            Refresh();
        }

        void Stand(int i, string site, float x, float z, float yaw, bool lit)
        {
            Vector3 foot = new Vector3(x,world.Surface(x,z),z);
            var stand = new GameObject(site + " oil brazier");
            stand.transform.SetParent(transform,false);
            stand.transform.SetPositionAndRotation(foot,Quaternion.Euler(0,yaw,0));
            stand.AddComponent<MeshFilter>().sharedMesh = ironwork;
            irons[i] = stand.AddComponent<MeshRenderer>();
            irons[i].sharedMaterial = ironInk;
            irons[i].shadowCastingMode = ShadowCastingMode.Off;
            world.PlaceSolidBox(site+" brazier feet",foot+Vector3.up*.46f,new Vector3(.36f,.92f,.36f),yaw);

            var flame = new GameObject("Flame and embers").AddComponent<SpriteRenderer>();
            flame.transform.SetParent(stand.transform,false);
            flame.transform.localPosition = Vector3.up*BowlHeight;
            flame.sharedMaterial = flameInk;
            world.FaceCamera(flame.transform);
            flames[i] = flame;
            SetLit(i,lit);
        }

        public bool TryToggleNearest()
        {
            int i = NearestIndex;
            if (i < 0) return false;
            SetLit(i,!burning[i]);
            Refresh();
            return true;
        }

        void SetLit(int i, bool lit)
        {
            burning[i] = lit;
            flames[i].enabled = lit;
            properties.SetFloat(KindleId,lit ? 1f : 0f);
            irons[i].SetPropertyBlock(properties);
        }

        void Update()
        {
            if (!placed) return;
            if (Keyboard.current?.fKey.wasPressedThisFrame == true && TryToggleNearest()) return;
            Refresh();
        }

        void Refresh()
        {
            float seconds = Time.time;
            for (int i = 0; i < Stands; i++)
            {
                float phase = seconds*(1f+i*.034f) + i*.41f;
                flames[i].sprite = frames[Mathf.FloorToInt(phase*10f) % FireFrames];
                float flicker = 1.50f + .052f*Mathf.Sin(phase*8.7f) + .029f*Mathf.Sin(phase*14.2f);
                Vector3 wick = Wick(i) + Vector3.up*.16f;
                braziers[i] = new Vector4(wick.x,wick.y,wick.z,burning[i] ? flicker : 0);
            }
            Shader.SetGlobalVectorArray(FireId,braziers);
        }

        void OnDisable()
        {
            if (!placed) return;
            System.Array.Clear(braziers,0,Stands);
            Shader.SetGlobalVectorArray(FireId,braziers);
            Shader.SetGlobalInteger(WindowCountId,0);
            Shader.SetGlobalInteger(LampCountId,0);
        }

        void OnDestroy()
        {
            foreach (var sprite in frames) if (sprite) Destroy(sprite);
            if (ironwork) Destroy(ironwork);
            if (ironInk) Destroy(ironInk);
            if (standPaint) Destroy(standPaint);
            if (flameInk) Destroy(flameInk);
        }

        // Closed rings and square staves keep the wrought tripod legible from
        // behind as well. Warm colour in the face's alpha selects the lit coals.
        static Mesh BrazierMesh()
        {
            var vertices = new List<Vector3>();
            var colors = new List<Color32>();
            var indices = new List<int>();
            Color32 ink = new(53,43,51,0), iron = new(92,75,76,0), pewter = new(150,129,113,0);
            Color32 oak = new(114,78,62,0), ferrule = new(164,116,80,0), coal = new(63,43,45,235);
            void Triangle(Vector3 a, Vector3 b, Vector3 c, Color32 tint)
            {
                int n = vertices.Count;
                vertices.Add(a);vertices.Add(b);vertices.Add(c);
                colors.Add(tint);colors.Add(tint);colors.Add(tint);
                indices.Add(n);indices.Add(n+1);indices.Add(n+2);
            }
            // Sweep from one oriented ring to the next, with a true bore
            // where the surface turns back in at the lip of the lamp.
            void Spool(Vector3 from, Vector3 to, float r1, float r2, int sides, Color32 tint)
            {
                Vector3 axis = (to - from).normalized;
                if (axis.y < 0) axis = -axis;
                Vector3 left = Vector3.Cross(axis,Vector3.forward).normalized;
                Vector3 away = Vector3.Cross(left,axis);
                Vector3 Ray(int j) => left*Mathf.Cos(j*2*Mathf.PI/sides) + away*Mathf.Sin(j*2*Mathf.PI/sides);
                for (int j=0;j<sides;j++)
                {
                    var d = Ray(j);
                    var e = Ray(j+1);
                    var a = from+d*r1; var b = from+e*r1;
                    var c = to+e*r2; var f = to+d*r2;
                    Triangle(a,f,c,tint);
                    Triangle(a,c,b,tint);
                }
            }
            void Ring(float lower,float upper,float near,float far,Color32 color) =>
                Spool(Vector3.up*lower,Vector3.up*upper,near,far,10,color);
            for (int i=0;i<3;i++)
            {
                float angle = i*2*Mathf.PI/3;
                var radial = new Vector3(Mathf.Cos(angle),0,Mathf.Sin(angle));
                var heel = radial*.237f;
                var neck = radial*.087f + Vector3.up*.806f;
                Spool(heel,neck,.048f,.062f,4,oak);
                Spool(heel-Vector3.up*.015f,Vector3.Lerp(heel,neck,.10f),.063f,.052f,5,iron);
                Spool(Vector3.Lerp(heel,neck,.54f),Vector3.Lerp(heel,neck,.61f),.067f,.065f,5,pewter);
                Vector3 cross = Quaternion.Euler(0,120,0)*radial*.11f+Vector3.up*.66f;
                Spool(Vector3.Lerp(heel,neck,.39f),cross,.023f,.023f,4,iron);
            }
            Ring(.43f,.48f,.163f,.154f,iron);
            Ring(.72f,.77f,.118f,.126f,ferrule);
            Ring(.77f,.84f,.111f,.166f,ink);
            Ring(.84f,.954f,.166f,.295f,iron);
            Ring(.954f,.982f,.295f,.302f,pewter);
            Ring(.982f,.991f,.302f,.257f,ferrule);
            Ring(.991f,.951f,.257f,.198f,ink);
            Ring(.951f,.952f,.198f,0,coal);
            var mesh = new Mesh { name = "Blacksmith's tripod with riveted oil bowl" };
            mesh.SetVertices(vertices);
            mesh.SetColors(colors);
            // Retain each photographed material in the surface register, including the coal bed.
            var surfaceIds = new Dictionary<Color32, int>
            {
                [ink] = 26, [iron] = 27, [pewter] = 28, [oak] = 29, [ferrule] = 30, [coal] = 31
            };
            var paints = new List<Vector2>(colors.Count);
            foreach (var c in colors)
                paints.Add(new Vector2(surfaceIds[c],0));
            mesh.SetUVs(1,paints);
            mesh.SetTriangles(indices,0);
            mesh.RecalculateNormals();
            mesh.RecalculateBounds();
            return mesh;
        }
    }
}
