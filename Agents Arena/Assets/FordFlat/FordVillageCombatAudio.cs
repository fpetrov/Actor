using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum CombatCue { PatrolShot, Crossbow, Wound, Death }
        private readonly AudioClip[] combatClips = new AudioClip[4];

        private static AudioClip MakeCombatClip(CombatCue cue)
        {
            const int rate = 22050;
            float duration = cue switch { CombatCue.PatrolShot => .28f, CombatCue.Crossbow => .19f,
                CombatCue.Wound => .2f, _ => .53f };
            var pcm = new float[Mathf.RoundToInt(rate * duration)];
            var noise = new System.Random(826 + (int)cue);
            float previous = 0;
            for (int i = 0; i < pcm.Length; i++)
            {
                float t = (float)i / rate;
                float attack = Mathf.Min(1, t * 700);
                float release = Mathf.Clamp01((duration - t) * 42);
                float sample = (float)noise.NextDouble() * 2 - 1;
                previous = Mathf.Lerp(previous, sample, .17f);
                float tone = cue switch
                {
                    CombatCue.PatrolShot => (.62f * previous + .33f * sample) * Mathf.Exp(-31 * t)
                        + Mathf.Sin(2 * Mathf.PI * (121 - 160 * t) * t) * .47f * Mathf.Exp(-17 * t),
                    CombatCue.Crossbow => (.52f * sample * Mathf.Exp(-49 * t)
                        + .42f * Mathf.Sin(2 * Mathf.PI * (580 - 730 * t) * t) * Mathf.Exp(-25 * t)),
                    CombatCue.Wound => .46f * previous * Mathf.Exp(-23 * t)
                        + .42f * Mathf.Sin(2 * Mathf.PI * (167 - 240 * t) * t) * Mathf.Exp(-17 * t),
                    _ => .63f * Mathf.Sin(2 * Mathf.PI * (142 - 101 * t) * t) * Mathf.Exp(-6 * t)
                        + .25f * previous * Mathf.Exp(-9 * t)
                };
                pcm[i] = tone * attack * release;
            }
            var clip = AudioClip.Create(cue.ToString(), pcm.Length, 1, rate, false);
            clip.SetData(pcm, 0);
            return clip;
        }

        private void PlayCombat(CombatCue cue, Vector2 position)
        {
            if (NetAuthority || (vigilControl && Application.isBatchMode)) return;
            float distance = Vector2.Distance(feet, position);
            float level = 1 - Mathf.InverseLerp(24, 154, distance);
            if (level <= 0) return;
            int index = (int)cue;
            if (!combatClips[index]) combatClips[index] = MakeCombatClip(cue);
            BellAudio().PlayOneShot(combatClips[index], level * 1.35f);
        }
    }
}
