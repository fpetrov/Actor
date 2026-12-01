using UnityEngine;
using UnityEngine.Rendering;

namespace Actor.Presentation.FordOrbit
{
    /// <summary>Draw the village on one grid, then print each sample as a whole screen pixel block.</summary>
    public sealed class FordOrbitPixelView : MonoBehaviour
    {
        const int PaperLayer = 29;
        const float PreferredGridHeight = 252f;
        Camera sceneCamera, display;
        Material ink;
        Transform paper;
        RenderTexture page;
        int width, height, lastScreenWidth, lastScreenHeight;

        public void Initialize(Camera source)
        {
            sceneCamera = source;
            source.cullingMask &= ~(1 << PaperLayer);
            display = new GameObject("Pixel output").AddComponent<Camera>();
            display.transform.SetParent(transform, false);
            display.transform.localPosition = Vector3.down * 1000;
            display.clearFlags = CameraClearFlags.SolidColor;
            display.backgroundColor = Color.black;
            display.cullingMask = 1 << PaperLayer;
            display.depth = source.depth + 1;
            display.orthographic = true;
            display.orthographicSize = .5f;
            display.nearClipPlane = .1f;
            display.farClipPlane = 2;
            display.allowHDR = display.allowMSAA = false;
            display.useOcclusionCulling = false;

            var sheet = GameObject.CreatePrimitive(PrimitiveType.Quad);
            sheet.name = "Village print";
            sheet.layer = PaperLayer;
            var collider = sheet.GetComponent<Collider>();
            collider.enabled = false;
            Destroy(collider);
            paper = sheet.transform;
            paper.SetParent(display.transform, false);
            var renderer = sheet.GetComponent<MeshRenderer>();
            renderer.shadowCastingMode = ShadowCastingMode.Off;
            renderer.receiveShadows = false;
            ink = new Material(Resources.Load<Shader>("FordOrbit/VillagePrint"));
            ink.SetTexture("_Pigments", Resources.Load<Texture2D>("FordOrbit/DuskPigments"));
            renderer.sharedMaterial = ink;
            FollowScreenSize();
        }

        void LateUpdate() => FollowScreenSize();

        void FollowScreenSize()
        {
            if (lastScreenWidth == Screen.width && lastScreenHeight == Screen.height) return;
            lastScreenWidth = Screen.width;
            lastScreenHeight = Screen.height;
            Resize(lastScreenWidth, lastScreenHeight);
        }

        public void Resize(int outputWidth, int outputHeight)
        {
            outputWidth = Mathf.Max(1, outputWidth);
            outputHeight = Mathf.Max(1, outputHeight);
            if (page && outputWidth == width && outputHeight == height) return;
            width = outputWidth;
            height = outputHeight;
            int step = Mathf.Max(1, Mathf.RoundToInt(height / PreferredGridHeight));
            int columns = (width + step - 1) / step;
            int rows = (height + step - 1) / step;
            if (!page || page.width != columns || page.height != rows)
            {
                ReleasePage();
                page = new RenderTexture(columns, rows, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB)
                {
                    name = "Ford village pixels", filterMode = FilterMode.Point, wrapMode = TextureWrapMode.Clamp,
                    antiAliasing = 1, useMipMap = false, autoGenerateMips = false
                };
                page.Create();
                sceneCamera.targetTexture = page;
                ink.mainTexture = page;
            }
            sceneCamera.aspect = (float)columns / rows;
            display.aspect = (float)width / height;
            // Align the first sample with the bottom-left corner. Odd window sizes crop only
            // the outermost row/column instead of distributing short pixels across the scene.
            paper.localScale = new Vector3((float)(columns * step) / height, (float)(rows * step) / height, 1);
            paper.localPosition = new Vector3((columns * step - width) * .5f / height,
                (rows * step - height) * .5f / height, 1);
        }

#if UNITY_EDITOR
        public Texture2D Capture(int outputWidth, int outputHeight)
        {
            int savedWidth = width, savedHeight = height;
            var previous = RenderTexture.active;
            var output = RenderTexture.GetTemporary(outputWidth, outputHeight, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            try
            {
                Resize(outputWidth, outputHeight);
                display.targetTexture = output;
                sceneCamera.Render();
                display.Render();
                RenderTexture.active = output;
                var image = new Texture2D(outputWidth, outputHeight, TextureFormat.RGB24, false);
                image.ReadPixels(new Rect(0, 0, outputWidth, outputHeight), 0, 0);
                image.Apply();
                return image;
            }
            finally
            {
                display.targetTexture = null;
                RenderTexture.active = previous;
                RenderTexture.ReleaseTemporary(output);
                Resize(savedWidth, savedHeight);
            }
        }
#endif

        void ReleasePage()
        {
            if (!page) return;
            if (sceneCamera) sceneCamera.targetTexture = null;
            page.Release();
            Destroy(page);
        }

        void OnDestroy()
        {
            ReleasePage();
            if (ink) Destroy(ink);
        }
    }
}
