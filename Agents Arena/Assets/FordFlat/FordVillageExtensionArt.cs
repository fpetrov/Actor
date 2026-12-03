using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        [Serializable] private sealed class ExtensionAlbum { public ExtensionDrawing[] drawings; }
        [Serializable] private sealed class ExtensionDrawing
        {
            public string name;
            public int width, height, columns, frameCount, pivotX, pivotY;
            public ExtensionClip[] clips;
        }
        [Serializable] private sealed class ExtensionClip
        {
            public string name;
            public int start, count;
            public float seconds;
        }

        private readonly List<Sprite> extensionFrames = new();

        private void LoadExtensionDrawings()
        {
            const string location = "FordFlat/Creatures/";
            var manifest = Resources.Load<TextAsset>(location + "Drawings");
            if (!manifest) return;
            foreach (var asset in JsonUtility.FromJson<ExtensionAlbum>(manifest.text).drawings)
            {
                // The server needs the two forms and their action timings. Market
                // renderers and the frontal screen effect exist only on clients.
                if (netHeadlessWorld && asset.name is not ("Werewolf" or "Vampire" or "BatFlight")) continue;
                var texture = Resources.Load<Texture2D>(location + asset.name);
                int rows = (asset.frameCount + asset.columns - 1) / asset.columns;
                if (!texture || texture.width != asset.width * asset.columns || texture.height != asset.height * rows)
                    throw new InvalidOperationException("Incorrect Ford drawing atlas: " + asset.name);
                var pivot = new Vector2(asset.pivotX / (float)asset.width, 1 - asset.pivotY / (float)asset.height);
                var frames = new Sprite[asset.frameCount];
                for (int i = 0; i < frames.Length; i++)
                {
                    var cell = new Rect(i % asset.columns * asset.width, (rows - 1 - i / asset.columns) * asset.height,
                        asset.width, asset.height);
                    var sprite = Sprite.Create(texture, cell, pivot, 32, 0, SpriteMeshType.FullRect);
                    sprite.name = asset.name + "_" + i;
                    sprite.hideFlags = HideFlags.DontSave;
                    frames[i] = sprite;
                    extensionFrames.Add(sprite);
                }
                var motions = new Motion[asset.clips.Length];
                for (int i = 0; i < motions.Length; i++)
                {
                    var clip = asset.clips[i];
                    var sequence = new Sprite[clip.count];
                    var times = new float[clip.count];
                    Array.Copy(frames, clip.start, sequence, 0, clip.count);
                    for (int j = 0; j < times.Length; j++) times[j] = clip.seconds * j;
                    motions[i] = new Motion { name = clip.name, frames = sequence, times = times, length = clip.count * clip.seconds };
                }
                library.Add(asset.name, new Drawing { name = asset.name, still = frames[0], motions = motions });
                // A transformed creature wears its own winter ink. The action API uses the
                // same winter lookup as villagers, so retain that lookup for both forms.
                if (asset.name is "Werewolf" or "Vampire" or "Witch" or "Engineer")
                    library.Add(asset.name + "Winter", library[asset.name]);
            }
        }

        private void ReleaseExtensionDrawings()
        {
            foreach (var frame in extensionFrames)
            {
                if (Application.isPlaying) Destroy(frame);
                else DestroyImmediate(frame);
            }
            extensionFrames.Clear();
        }
    }
}
