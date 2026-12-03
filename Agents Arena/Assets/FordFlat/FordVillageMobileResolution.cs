#if UNITY_ANDROID || UNITY_EDITOR
using System;
using UnityEngine;
using UnityEngine.Experimental.Rendering;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private RenderTexture mobileWorld;
        private Camera mobileDisplay;
        private Material mobileDisplayInk;
        private bool mobileResolutionEnabled;
        private int mobileOutputWidth, mobileOutputHeight;

        private void BeginMobileResolution()
        {
            // Repeat the same device workload at panel resolution for profiling.
            if (Array.IndexOf(Environment.GetCommandLineArgs(), "-ford-native-world") >= 0)
            {
                Debug.Log("Ford mobile world uses panel resolution.");
                return;
            }
            mobileResolutionEnabled = true;
            UpdateMobileResolution();
        }

        private void UpdateMobileResolution()
        {
            if (!mobileResolutionEnabled) return;
            int width = Screen.width, height = Screen.height;
            if (width == mobileOutputWidth && height == mobileOutputHeight)
            {
                // Android can drop render textures while the app is suspended.
                if (mobileWorld && !mobileWorld.IsCreated() && !mobileWorld.Create())
                {
                    mobileResolutionEnabled = false;
                    ReleaseMobileResolution();
                    Debug.LogWarning("Ford scaled target was lost. Using panel resolution.");
                }
                return;
            }
            mobileOutputWidth = width;
            mobileOutputHeight = height;
            ReleaseMobileResolution();
            // At the usual zoom the view contains 272 art pixels vertically. Keep enough
            // samples to resolve thin paint and subpixel silhouettes during camera turns.
            if (height < 720 || width < height || villageCamera.targetTexture) return;

            if (!mobileDisplayInk)
            {
                var shader = Resources.Load<Shader>("FordFlat/MobileVillageDisplay");
                if (!shader || !shader.isSupported) return;
                mobileDisplayInk = new Material(shader) { hideFlags = HideFlags.DontSave };
            }

            var format = GraphicsFormat.B10G11R11_UFloatPack32;
            if (!SystemInfo.IsFormatSupported(format, GraphicsFormatUsage.Render | GraphicsFormatUsage.Blend | GraphicsFormatUsage.Sample))
                format = SystemInfo.GetGraphicsFormat(DefaultFormat.HDR);
            var descriptor = new RenderTextureDescriptor((width + 1) / 2, (height + 1) / 2, format, 24);
            var target = new RenderTexture(descriptor)
            {
                name = "Ford mobile world",
                filterMode = FilterMode.Point,
                wrapMode = TextureWrapMode.Clamp,
                hideFlags = HideFlags.DontSave
            };
            if (!target.Create())
            {
                Destroy(target);
                return;
            }

            mobileWorld = target;
            villageCamera.targetTexture = target;
            villageCamera.aspect = width / (float)height;

            // URP schedules IMGUI only when a camera resolves to the screen. This
            // second camera draws no scene geometry and presents the GUI at native size.
            if (!mobileDisplay)
            {
                var display = new GameObject("Phone display");
                display.transform.SetParent(transform, false);
                mobileDisplay = display.AddComponent<Camera>();
                mobileDisplay.targetDisplay = villageCamera.targetDisplay;
                mobileDisplay.depth = villageCamera.depth + 1;
                mobileDisplay.cullingMask = 0;
                mobileDisplay.clearFlags = CameraClearFlags.SolidColor;
                mobileDisplay.backgroundColor = villageCamera.backgroundColor;
                mobileDisplay.allowHDR = false;
                mobileDisplay.allowMSAA = false;
                mobileDisplay.useOcclusionCulling = false;
            }
            mobileDisplay.enabled = true;
            Debug.Log($"Ford mobile world {target.width}x{target.height} ({target.graphicsFormat}) on {width}x{height}.");
        }

        private void DrawMobileWorld()
        {
            if (!mobileWorld || !mobileWorld.IsCreated()) return;
            // The art contains linear HDR light. Present it with the same transfer
            // function as the native camera before IMGUI draws the sRGB HUD textures.
            mobileDisplayInk.SetFloat("_FordEncodeSRGB", Display.main.requiresSrgbBlitToBackbuffer ? 1f : 0f);
            Graphics.DrawTexture(new Rect(0, 0, Screen.width, Screen.height), mobileWorld, mobileDisplayInk);
        }

        private void DisposeMobileResolution()
        {
            ReleaseMobileResolution();
            if (mobileDisplayInk) Destroy(mobileDisplayInk);
        }

        private void ReleaseMobileResolution()
        {
            if (mobileDisplay) mobileDisplay.enabled = false;
            if (!mobileWorld) return;
            if (villageCamera && villageCamera.targetTexture == mobileWorld)
            {
                villageCamera.targetTexture = null;
                villageCamera.ResetAspect();
            }
            mobileWorld.Release();
            Destroy(mobileWorld);
            mobileWorld = null;
        }
    }
}
#endif
