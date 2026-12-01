#if !UNITY_SERVER
using AgentsArena.ActorProtocol.V1;
using UnityEngine;
using UnityEngine.UIElements;

namespace Actor.UI
{
    // One player's instrument, drawn only from their acknowledged task observation.
    internal sealed class TaskInstrument : VisualElement
    {
        private static readonly Color Grid = new Color32(77, 99, 90, 255);
        private static readonly Color Brass = new Color32(225, 187, 124, 255);
        private static readonly Color Phosphor = new Color32(157, 208, 175, 255);
        private readonly SocialOwnTaskWorkObservation state;
        private readonly uint duration;
        private int graduation = -1;

        internal TaskInstrument(SocialOwnTaskWorkObservation observation, uint durationMs)
        {
            state = observation;
            duration = durationMs;
            pickingMode = PickingMode.Ignore;
            AddToClassList("task-instrument");
            generateVisualContent += Draw;
        }

        internal void SetClock(long now)
        {
            if (state.Mechanic != SocialTaskMechanic.MaintenanceHold || duration == 0) return;
            int next = Mathf.Clamp(Mathf.FloorToInt(36 * (1f - (float)(state.DeadlineUnixMs - now) / duration)), 0, 36);
            if (next == graduation) return;
            graduation = next;
            MarkDirtyRepaint();
        }

        private static void Line(Painter2D pen, Color color, float width, Vector2 from, Vector2 to)
        {
            pen.lineWidth = width; pen.strokeColor = color;
            pen.BeginPath(); pen.MoveTo(from); pen.LineTo(to); pen.Stroke();
        }

        private static void Contact(Painter2D pen, Vector2 position, Color color, float radius)
        {
            pen.fillColor = color;
            pen.BeginPath(); pen.Arc(position, radius, 0, 360); pen.ClosePath(); pen.Fill();
        }

        private void Draw(MeshGenerationContext context)
        {
            var pen = context.painter2D;
            float w = contentRect.width, h = contentRect.height, mid = h * .5f;
            if (w < 64 || h < 20) return;
            for (int n = 0; n <= 20; n++)
            {
                float x = Mathf.Lerp(12, w-12, n / 20f);
                Line(pen, Grid, 1, new Vector2(x, h-5), new Vector2(x, h-(n%5 == 0 ? 12 : 8)));
            }
            if (state.Mechanic == SocialTaskMechanic.CircuitCalibration)
            {
                int active = (int)state.RequiredChoice - (int)SocialTaskChoice.Alpha;
                for (int n = 0; n < 3; n++)
                {
                    float x = (n + .5f) * w / 3;
                    var contact = new Vector2(x, mid);
                    Line(pen, Grid, 2, new Vector2(x, 4), contact);
                    Contact(pen, contact, n == active ? Brass : Grid, n == active ? 8 : 5);
                    Contact(pen, contact, n == active ? Color.black : Phosphor, 2);
                }
            }
            else if (state.Mechanic == SocialTaskMechanic.SensorObservation)
            {
                var first = new Vector2(w*.22f, mid);
                var second = new Vector2(w*.78f, mid-Mathf.Clamp(state.SampleB-state.SampleA, -1, 1)*h*.25f);
                Line(pen, Grid, 1, new Vector2(10, mid), new Vector2(w-10, mid));
                Contact(pen, first, Brass, 4);
                if (state.SampleBReady)
                {
                    Line(pen, Phosphor, 2, first, second);
                    Contact(pen, second, Phosphor, 4);
                }
            }
            else
            {
                for (int n = 0; n < 36; n++)
                {
                    float x = Mathf.Lerp(13, w-13, n / 35f);
                    Line(pen, n < graduation ? Phosphor : Grid, 3, new Vector2(x, mid-6), new Vector2(x, mid+6));
                }
            }
        }
    }
}
#endif
