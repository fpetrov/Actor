using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private struct ViewPiece
        {
            public SpriteRenderer ink;
            public Transform transform;
            public Vector2 root, attachment;
            public float bias;
#if UNITY_ANDROID && !UNITY_EDITOR
            [System.NonSerialized] public float visibilityRadius;
            [System.NonSerialized] public float posedAngle;
#endif
        }

        private readonly List<ViewPiece> standingScenery = new();
        private Vector2? facadeRoot;
        [SerializeField, HideInInspector] private int quarterTurn;
        private float viewAngle, turnStart, turnTarget, turnProgress = 1;
        private float turnVelocity, initialTurnVelocity;
        private float viewCos = 1, viewSin;
        private Quaternion upright = Quaternion.identity;
        private static readonly int ViewAxesId = Shader.PropertyToID("_FordViewAxes");

        // Coordinates in the painted map increase towards the right and bottom of the page.
        private Vector2 ToScreen(Vector2 p) => new(viewCos * p.x - viewSin * p.y, viewSin * p.x + viewCos * p.y);
        private Vector2 FromScreen(Vector2 p) => new(viewCos * p.x + viewSin * p.y, -viewSin * p.x + viewCos * p.y);
        private int ViewDepth(Vector2 root, float bias = 0) => 3200 + Mathf.RoundToInt(viewSin * root.x + viewCos * root.y + bias);

        private void RegisterScenery(SpriteRenderer ink, Vector2 at, int order, Vector2? inkRoot)
        {
            if (flatView && flatView.Attach(ink, at, this)) return;
            // Painted crossings, the soil and river reflections lie flat in the map plane.
            if (ink.name == "Landing") ink.sortingOrder = -2150;
            if (ink.sortingOrder < -500)
            {
                ink.transform.localPosition += Vector3.forward * (-ink.sortingOrder*.001f+3);
                return;
            }
            if (ink.name is "Traveller" or "Breath" || solids.ContainsKey(ink.name)) return;
            // The near and far leaves of a single upright tuft rotate about one root.
            // Its painted offset stays in the screen plane as the camera orbits.
            Vector2 root = inkRoot ?? (facadeRoot.HasValue ? new Vector2(at.x,facadeRoot.Value.y) : at);
            if (facades.Contains(ink.sprite.texture))
            {
                var props = new MaterialPropertyBlock();
                props.SetVector("_FordPaintOrigin", new Vector4(at.x/map.pixelsPerUnit,-at.y/map.pixelsPerUnit,1,0));
                ink.SetPropertyBlock(props);
            }
            var piece = new ViewPiece { ink = ink, transform = ink.transform, root = root, attachment = at - root, bias = order - root.y };
#if UNITY_ANDROID && !UNITY_EDITOR
            piece.posedAngle = viewAngle;
#endif
            standingScenery.Add(piece);
            PoseScenery(piece);
        }

        private void PoseScenery(ViewPiece p)
        {
            int order = ViewDepth(p.root, p.bias);
            p.transform.SetLocalPositionAndRotation(World(p.root + FromScreen(p.attachment)) + DepthOffset(order), upright);
            p.ink.sortingOrder = order;
        }

        private static Vector3 DepthOffset(int order) => Vector3.back * ((order-3200)*.001f);

        private void PoseFigure(SpriteRenderer ink, Vector2 groundPoint, float lift = 0, int bias = 0)
        {
            int order = ViewDepth(groundPoint, bias);
            ink.transform.SetLocalPositionAndRotation(World(groundPoint + FromScreen(Vector2.down * lift)) + DepthOffset(order), upright);
            ink.sortingOrder = order;
        }

        private void UpdateView(float dt, Keyboard keys)
        {
            int step;
            if (flatView)
            {
                int left = keys?.qKey.wasPressedThisFrame == true ? 1 : 0;
                int right = keys?.eKey.wasPressedThisFrame == true ? 1 : 0;
                int held = (keys?.eKey.isPressed == true ? 1 : 0) - (keys?.qKey.isPressed == true ? 1 : 0);
                step = flatView.TakeTurn(right-left,held);
            }
            else step = keys?.qKey.wasPressedThisFrame == true ? (keys.shiftKey.isPressed ? -1 : 1) : 0;
            if (step != 0)
            {
                quarterTurn = flatView ? flatView.TargetBearing : (quarterTurn + step + 4) % 4;
                turnStart = viewAngle;
                float target = quarterTurn * (flatView ? 45 : 90);
                turnTarget = viewAngle + Mathf.DeltaAngle(viewAngle, target);
                initialTurnVelocity = turnVelocity;
                turnProgress = 0;
            }
            if (turnProgress >= 1 && dt > 0 && step == 0) return;
            float duration = flatView ? .39f : .32f;
            turnProgress = dt == 0 ? 1 : Mathf.Min(1, turnProgress + dt / duration);
            float t = turnProgress;
            if (t >= 1)
            {
                viewAngle = quarterTurn * (flatView ? 45 : 90);
                turnVelocity = 0;
            }
            else if (flatView)
            {
                // A second key press can arrive mid-arc. Match the current angular
                // velocity at the splice, including a short braking arc on reversal.
                float distance = turnTarget - turnStart;
                float tangent = Mathf.Clamp(initialTurnVelocity*duration,-2*Mathf.Abs(distance),2*Mathf.Abs(distance));
                float remaining = 1-t;
                viewAngle = turnStart + distance*t*t*(3-2*t) + tangent*t*remaining*remaining;
                turnVelocity = (6*distance*t*remaining + tangent*remaining*(1-3*t))/duration;
            }
            else viewAngle = Mathf.SmoothStep(turnStart,turnTarget,t);
            viewCos = Mathf.Cos(viewAngle * Mathf.Deg2Rad);
            viewSin = Mathf.Sin(viewAngle * Mathf.Deg2Rad);
            if (turnProgress == 1 && (!flatView || (quarterTurn & 1) == 0))
            {
                viewCos = Mathf.Round(viewCos);
                viewSin = Mathf.Round(viewSin);
            }
            if (flatView) flatView.SetAngle(viewAngle);
            upright = Quaternion.Euler(0, 0, viewAngle);
            villageCamera.transform.rotation = upright;
            Shader.SetGlobalVector(ViewAxesId, new Vector4(viewCos, viewSin, 0, 0));
#if UNITY_ANDROID && !UNITY_EDITOR
            // Android refreshes only the scenery that can reach the final camera frustum
            // after player movement and camera follow have run.
            if (flatView && !netHeadlessWorld) return;
#endif
            foreach (var p in standingScenery) PoseScenery(p);
        }
    }
}
