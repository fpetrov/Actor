using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private void PlantGarden(Vector2 origin, int depth, bool flip)
        {
            var bed = library["GardenPlants"];
            var soil = Place("Tilled earth", bed.Find("Soil").frames[0], origin, -3450);
            soil.flipX = flip;
            float sign = flip ? -1 : 1;
            for (int row = 0; row < 4; row++)
                for (int group = 0; group < 3; group++)
                {
                    Vector2 root = origin + new Vector2(sign * (-20 + group * 16 + 2 * (row % 2)), -28 + row * 6);
                    string patch = $"{row}{group}";
                    AddLeafCluster(bed, "Back" + patch, root, depth - 29 + row * 6, flip, 0, false);
                    AddLeafCluster(bed, "Front" + patch, root + Vector2.up * 2, depth - 25 + row * 6, flip, 0, false, flatView ? root : null);
                }
        }

        private void PlantFacade(string house, Vector2 origin, int depth, bool flip)
        {
            var leaves = library["GardenPlants"];
            void Plant(string name, float x, int y, bool hanging = false)
            {
                Vector2 root = origin + new Vector2(flip ? -x : x, y);
                AddLeafCluster(leaves, name, root, depth + 1, flip, -y, hanging);
                if (!hanging)
                {
                    var near = Place("Foot of " + name, library["GrassFringe"].Find("Herbs").frames[0],
                        new Vector2(root.x, origin.y + 1), depth + 3);
                    near.flipX = flip;
                }
            }
            switch (house)
            {
                case "HerbCottage":
                    Plant("Lavender", -37.5f, -18); Plant("PotHerb", -22.5f, -17); Plant("BoxHerbs", 32.5f, -19);
                    Plant("DryLeft", -34.5f, -47, true); Plant("DryDoor", -1.5f, -47, true); Plant("DryRight", 33.5f, -47, true);
                    break;
                case "FerryHouse": Plant("BankLeft", -48.5f, -10); Plant("BankRight", 49.5f, -9); break;
                case "Shrine": Plant("IvyLeft", -23, -8); Plant("IvyRight", 21, -9); break;
            }
        }

        private void AddLeafCluster(Drawing leaves, string tag, Vector2 root, int depth, bool flip,
            float contactBelow, bool hanging, Vector2? inkRoot = null)
        {
            var sprite = leaves.Find(tag).frames[0];
            var renderer = Place(tag, sprite, root, depth, inkRoot: inkRoot);
            renderer.flipX = flip;
            moving.Add(new Moving { renderer = renderer, pixel = root, height = Mathf.Max(4, sprite.rect.height - 2),
                brushRadius = Mathf.Clamp(sprite.rect.width * .48f, 5, 15), windOnly = hanging, contactBelow = contactBelow });
        }
    }
}
