#if UNITY_ANDROID || UNITY_EDITOR
using System.Collections;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private Shader mobileBackupShader;

        // Inspect the actual display after presentation, including the device's real depth
        // attachment. The central patch is clear of the touch HUD. Weather has a separate
        // material and would otherwise look like a successful world draw on an empty map.
        private IEnumerator CheckMobileWorldRendering()
        {
            var endOfFrame = new WaitForEndOfFrame();
            var sample = new Texture2D(Mathf.Clamp(Screen.width / 8, 64, 256), 32, TextureFormat.RGBA32, false);
            try
            {
                int emptyFrames = 0;
                while (emptyFrames < 2)
                {
                    yield return null;
                    if (!Application.isFocused || TouchMode != TouchWorld || Screen.width < sample.width || Screen.height < sample.height)
                        continue;

                    bool previous = weatherVeil.forceRenderingOff;
                    try
                    {
                        weatherVeil.forceRenderingOff = true;
                        yield return endOfFrame;
                        if (!Application.isFocused || TouchMode != TouchWorld) continue;
                        var active = RenderTexture.active;
                        try
                        {
                            RenderTexture.active = null;
                            if (HasMobileWorldPixels(sample, Screen.width, Screen.height)) yield break;
                        }
                        finally { RenderTexture.active = active; }
                        emptyFrames++;
                    }
                    finally { if (weatherVeil) weatherVeil.forceRenderingOff = previous; }

                    if (emptyFrames == 2 && mobileWorld)
                    {
                        // A working sprite shader can still be hidden by a failed offscreen
                        // resolve. Retry on the native backbuffer before changing materials.
                        mobileResolutionEnabled = false;
                        ReleaseMobileResolution();
                        Debug.LogWarning("Ford scaled world was blank. Retrying at panel resolution.");
                        emptyFrames = 0;
                    }
                }
                ActivateMobileBackup();
            }
            finally { Destroy(sample); }
        }

        private static bool HasMobileWorldPixels(Texture2D sample, int width, int height)
        {
            // Read across the traveller and the ground on both sides. The bright and dark
            // pixels of even the night palette vary. A cleared or error-pink frame is flat.
            var patch = new Rect((width - sample.width) / 2, (height - sample.height) / 2,
                sample.width, sample.height);
            sample.ReadPixels(patch, 0, 0, false);
            var pixels = sample.GetRawTextureData<Color32>();
            var first = pixels[0];
            int different = 0;
            foreach (var p in pixels)
            {
                if (Mathf.Abs(p.r - first.r) + Mathf.Abs(p.g - first.g) + Mathf.Abs(p.b - first.b) > 12 &&
                    ++different >= 12) return true;
            }
            return false;
        }

        private void ActivateMobileBackup()
        {
            var shader = Resources.Load<Shader>("FordFlat/MobileVillageInk");
            if (!shader || !shader.isSupported)
            {
                Debug.LogError($"Ford world was blank on {SystemInfo.graphicsDeviceName} ({SystemInfo.graphicsDeviceType}). The backup shader is unavailable.");
                return;
            }
            mobileBackupShader = shader;
            foreach (var material in materials.Values) material.shader = shader;
            flatView.UseMobileBackupForEdges(shader);
            Debug.LogWarning($"Ford world was blank on {SystemInfo.graphicsDeviceName} ({SystemInfo.graphicsDeviceType}). Switched to native sprite cels.");
        }
    }
}
#endif
