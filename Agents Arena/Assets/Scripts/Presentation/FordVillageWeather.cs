using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        public Shader weatherShader;
        public AudioClip thunderClip;
        private AudioSource thunder;
        private enum NightWeather { Rain, Fog, Blizzard, Thunderstorm }
        [SerializeField, HideInInspector] private NightWeather nightWeather;
        [SerializeField, HideInInspector] private bool nightSelected;
        private Vector4 weatherWeights;
        private Material skyMaterial;
        private SpriteRenderer weatherVeil;
        private float nextStrike, strikeAt = -1000f, strikeSeed, airSeed;
        private Vector2 strikeGround;
        private static readonly int AirId = Shader.PropertyToID("_FordAir");
        private static readonly int StrikeId = Shader.PropertyToID("_FordStrike");

        private void CreateNightSky(Vector2 centre)
        {
            var veil = new GameObject("Night air").transform;
            veil.SetParent(renderedVillage, false);
            veil.localPosition = World(centre);
            weatherVeil = veil.gameObject.AddComponent<SpriteRenderer>();
            weatherVeil.sprite = ground;
            weatherVeil.sortingOrder = 16000;
            skyMaterial = new Material(weatherShader) { hideFlags = HideFlags.DontSave };
            skyMaterial.SetFloat("_PixelsPerUnit", map.pixelsPerUnit);
            skyMaterial.SetFloat("_OrbitWeather", flatView ? 1f : 0f);
#if UNITY_ANDROID
            if (flatView) skyMaterial.EnableKeyword("FORD_FLAT_WEATHER");
#endif
            skyMaterial.SetTexture("_Lamplight", lanternLight.texture);
            weatherVeil.sharedMaterial = skyMaterial;
            thunder = veil.gameObject.AddComponent<AudioSource>();
            thunder.playOnAwake = false;
            thunder.clip = thunderClip;
            thunder.volume = .42f;
            airSeed = Between(0, 800);
        }

        private static NightWeather WeatherForRoll(int roll) => roll < 32 ? NightWeather.Rain :
            roll < 61 ? NightWeather.Fog : roll < 83 ? NightWeather.Blizzard : NightWeather.Thunderstorm;

        private void UpdateNightSky(float dt, float time, bool preview)
        {
            bool night = timeOfDay >= .72f || timeOfDay < .28f;
            if (!(NetGuest && netHasWeather) && night && (!nightSelected || preview))
            {
                var sky = study?.Get(Draw.Sky, watchDay) ?? weather;
                nightWeather = nightSelected ? (NightWeather)(((int)nightWeather + 1) % 4) : WeatherForRoll(sky.Next(100));
                nextStrike = time + Between(2.5f, 5f);
                strikeAt = -1000;
            }
            if ((!night || preview) && thunder.isPlaying) thunder.Stop();
            nightSelected = night;
            float sun = -Mathf.Cos(timeOfDay * 2 * Mathf.PI);
            float intensity = 1 - Ramp(-.38f, .11f, sun);
            Vector4 target = Vector4.zero;
            if (night) target[(int)nightWeather] = intensity;
            weatherWeights = night ? Vector4.MoveTowards(weatherWeights, target, dt * .75f) : Vector4.zero;
            if (!(NetGuest && netHasWeather) && night && nightWeather == NightWeather.Thunderstorm && weatherWeights.w > .45f && time >= nextStrike)
            {
                float side = weather.Next(2) == 0 ? -1 : 1;
                Vector2 offset = new(side * Between(30, 90), Between(-26, 40));
                // Pick the visible side once. The flash and its ground lighting then stay at this spot.
                float pan = side * .32f;
                if (flatView)
                {
                    var screen = ToScreen(feet - cameraFocus) + offset;
                    float halfHeight = villageCamera.orthographicSize * map.pixelsPerUnit;
                    float halfWidth = halfHeight * villageCamera.aspect;
                    screen.x = Mathf.Clamp(screen.x, -.88f * halfWidth, .88f * halfWidth);
                    screen.y = Mathf.Clamp(screen.y, -.78f * halfHeight, .85f * halfHeight);
                    strikeGround = cameraFocus + FromScreen(screen);
                    pan = .55f * screen.x / halfWidth;
                }
                else strikeGround = feet + offset;
                strikeSeed = Between(1, 400);
                strikeAt = time;
                if (Application.isPlaying && thunderClip)
                {
                    thunder.pitch = Between(.91f, 1.06f);
                    thunder.panStereo = pan;
                    thunder.PlayDelayed(.17f + Vector2.Distance(feet, strikeGround) * .006f);
                }
                nextStrike = time + Between(9, 19);
            }
            float age = time - strikeAt;
            float flash = age < .85f && age >= 0 ? Mathf.Min(1, age * 48) * Mathf.Exp(-age * 6) * weatherWeights.w : 0;
            Shader.SetGlobalVector(AirId, weatherWeights);
            Shader.SetGlobalVector(StrikeId, new Vector4(strikeGround.x, strikeGround.y, flash, strikeSeed));
            skyMaterial.SetFloat("_DriftClock", time + airSeed);
            weatherVeil.enabled = weatherWeights.sqrMagnitude > .00001f;
        }

        private float WeatherBend(Vector2 at, float time) =>
            (weatherWeights.z * 2.4f + weatherWeights.w * 1.6f + weatherWeights.x * .45f)
            * (.45f + .55f * Mathf.Sin(at.x * .019f + at.y * .009f - time * 2.1f));
    }
}
