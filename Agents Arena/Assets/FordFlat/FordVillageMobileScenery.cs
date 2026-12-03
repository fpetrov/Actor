#if UNITY_ANDROID && !UNITY_EDITOR
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private const float SceneryCellSize = 16;
        private readonly List<Moving> visibleMobileScenery = new();
        private Vector2 mobileSceneryCentre = new(float.PositiveInfinity, float.PositiveInfinity);
        private Vector2 mobileSceneryHalf;
        private float mobileSceneryAngle;

        private void PrepareMobileScenery()
        {
            var artRadii = new Dictionary<Drawing, float>();
            float SpriteRadius(Sprite sprite)
            {
                var rect = sprite.rect;
                var pivot = sprite.pivot;
                float x = Mathf.Max(pivot.x, rect.width - pivot.x);
                float y = Mathf.Max(pivot.y, rect.height - pivot.y);
                return Mathf.Sqrt(x * x + y * y) * map.pixelsPerUnit / sprite.pixelsPerUnit;
            }

            float ArtRadius(SpriteRenderer ink)
            {
                if (!library.TryGetValue(ink.name, out var drawing)) return SpriteRadius(ink.sprite);
                if (artRadii.TryGetValue(drawing, out var radius)) return radius;
                radius = SpriteRadius(drawing.still);
                foreach (var clip in drawing.motions)
                    foreach (var sprite in clip.frames)
                        radius = Mathf.Max(radius, SpriteRadius(sprite));
                artRadii.Add(drawing, radius);
                return radius;
            }

            const float bendAllowance = 8;
            foreach (var item in moving) item.visibilityRadius = ArtRadius(item.renderer) + bendAllowance;
            for (int i = 0; i < standingScenery.Count; i++)
            {
                var piece = standingScenery[i];
                piece.visibilityRadius = ArtRadius(piece.ink) + piece.attachment.magnitude + bendAllowance;
                standingScenery[i] = piece;
            }
        }

        private void RefreshMobileScenery()
        {
            // Bucket the camera position so subpixel follow movement does not scan the whole map
            // each frame. The extra cell covers the maximum projected error at any bearing.
            Vector2 centre = new(Mathf.Round(cameraFocus.x / SceneryCellSize) * SceneryCellSize,
                                 Mathf.Round(cameraFocus.y / SceneryCellSize) * SceneryCellSize);
            Vector2 half = ViewHalf;
            if (centre == mobileSceneryCentre && half == mobileSceneryHalf && viewAngle == mobileSceneryAngle) return;
            mobileSceneryCentre = centre;
            mobileSceneryHalf = half;
            mobileSceneryAngle = viewAngle;
            half += Vector2.one * (SceneryCellSize + 16);
            bool NearView(Vector2 point, float radius)
            {
                var offset = ToScreen(point - centre);
                return Mathf.Abs(offset.x) <= half.x + radius && Mathf.Abs(offset.y) <= half.y + radius;
            }

            visibleMobileScenery.Clear();
            foreach (var item in moving)
                if (NearView(item.pixel, item.visibilityRadius)) visibleMobileScenery.Add(item);

            for (int i = 0; i < standingScenery.Count; i++)
            {
                var piece = standingScenery[i];
                // A rotation-invariant radius covers both the cached pose and its next one.
                // Props outside it remain outside the camera even with the old transform.
                if (piece.posedAngle == viewAngle || !NearView(piece.root, piece.visibilityRadius)) continue;
                PoseScenery(piece);
                piece.posedAngle = viewAngle;
                standingScenery[i] = piece;
            }
        }
    }
}
#endif
