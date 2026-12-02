using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private readonly HashSet<Texture> solidSheets = new();
        private Sprite trackedPose;
        private bool trackedFlip;
        private static readonly int PoseTextureId = Shader.PropertyToID("_FordTravellerTex");
        private static readonly int PoseAnchorId = Shader.PropertyToID("_FordPoseAnchor");
        private static readonly int PoseRectId = Shader.PropertyToID("_FordPoseRect");

        private void PrepareCover()
        {
            foreach (var name in new[] {
                "Bakehouse", "HerbCottage", "OilHouse", "Watermill", "Shrine", "FerryHouse", "Granary",
                "Belfry", "Carpentry", "Fir", "BentFir", "Birch", "Oak", "Willow", "Boulder", "Cart",
                "Fence", "FallenTrunk", "Supplies", "Woodpile", "Well", "Sawhorse", "GraveMarker",
                "LampPost", "OilTorch", "Rowboat", "BarleySheaf"
            })
                solidSheets.Add(library[name].still.texture);
        }

        private void TrackTravellerInk()
        {
            var focus = flatView && CouncilSpectating ? ObservedSurvivor() : localResident;
            var figure = flatView && CouncilClearingOccupied ? CouncilPortraitFigure(focus) : focus?.figure;
            if (!figure) figure = player;
            var pose = figure.sprite;
            if (trackedPose == pose && trackedFlip == figure.flipX) return;
            trackedFlip = figure.flipX;
            Shader.SetGlobalFloat("_FordPoseFlip",trackedFlip ? -1 : 1);
            trackedPose = pose;
            // Aseprite clips use atlas subrects and canvas-space pivots. Track the actual
            // animation pose so the rim follows the sleeve, hat and every walking frame.
            var rect = pose.rect;
            var texture = pose.texture;
            Shader.SetGlobalTexture(PoseTextureId, texture);
            Shader.SetGlobalVector(PoseRectId, new Vector4(rect.xMin, rect.yMin, rect.xMax, rect.yMax));
            Shader.SetGlobalVector(PoseAnchorId, new Vector4(rect.x + pose.pivot.x, rect.y + pose.pivot.y,
                1f / texture.width, 1f / texture.height));
        }
    }
}
