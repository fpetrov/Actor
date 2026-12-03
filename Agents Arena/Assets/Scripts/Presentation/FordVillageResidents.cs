using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private sealed class Resident
        {
            public Drawing role, winter;
            public SpriteRenderer figure, breath;
            public Motion usual;
            public Vector2 at, plumeOrigin, drift;
            public string facing;
            public float offset, nextBreath, exhaleAt = -20, nextShiver, coldAt = -20, waitAtFire;
            public Fixture hearth;
        }
        private readonly List<Resident> residents = new();
        private Resident localResident;
        private Motion exhale;

        private Resident AddResident(Drawing role, SpriteRenderer figure, Motion usual, Vector2 at)
        {
            exhale ??= library["WinterBreath"].Find("Exhale");
            var puff = Place("Breath", exhale.frames[0], at, figure.sortingOrder + 1);
            puff.enabled = false;
            var person = new Resident { role = role, winter = library[role.name + "Winter"], figure = figure,
                at = at, breath = puff, usual = usual, offset = Between(0, 5),
                facing = usual?.name == "IdleSouth" ? "South" : "East" };
            residents.Add(person);
            return person;
        }

        private Fixture HeatAt(Vector2 position)
        {
            Fixture nearest = null;
            float best = 29 * 29;
            foreach (var torch in torches)
            {
                float d = (position - (Vector2)torch.position).sqrMagnitude;
                if (!torch.lit || d > best) continue;
                best = d;
                nearest = torch;
            }
            if (councilHearth != null && (position-councilFireAt).sqrMagnitude < best) return councilHearth;
            return nearest;
        }

        private static string FacingFire(Vector2 delta) => Mathf.Abs(delta.x) > Mathf.Abs(delta.y)
            ? (delta.x >= 0 ? "East" : "West") : (delta.y >= 0 ? "South" : "North");

        private void UpdateResidents(float time, float dt)
        {
            bool cold = nightSelected && (timeOfDay >= .752f || timeOfDay <= .25f);
            foreach (var resident in residents)
            {
                bool local = resident == localResident;
                bool busy = false;
                if (local)
                {
                    var role = CurrentBody;
                    if (resident.role != role)
                    {
                        resident.role = role;
                        resident.winter = library[role.name + "Winter"];
                        resident.coldAt = resident.exhaleAt = -20;
                        resident.waitAtFire = 0;
                    }
                    resident.at = feet;
                    resident.facing = heading;
                    busy = action != null || previousFeet != feet || ChangingShape;
                }
                else if (NetOwnsResidentPose(resident))
                    busy = NetResidentMoving(resident);
                else if (IsSecondTraveller(resident) || IsWatchHunter(resident))
                    busy = resident == secondTraveller ? secondMoving : hunterMoving;
                else if (resident.usual != null) SetDrawing(resident.figure, resident.usual.At(time + resident.offset));

                if (!cold)
                {
                    resident.breath.enabled = false;
                    resident.waitAtFire = 0;
                    resident.hearth = null;
                    resident.coldAt = resident.exhaleAt = -20;
                    resident.nextBreath = resident.nextShiver = 0;
                    resident.figure.color = Color.white;
                    continue;
                }
                if (resident.nextBreath == 0)
                {
                    resident.nextBreath = time + Between(.8f, 4.5f);
                    resident.nextShiver = time + Between(4, 15);
                }

                var fire = busy ? null : HeatAt(resident.at);
                if (fire != resident.hearth) resident.waitAtFire = 0;
                resident.hearth = fire;
                resident.waitAtFire = fire == null ? 0 : resident.waitAtFire + dt;
                bool warming = resident.waitAtFire >= 2.8f;
                if (busy || fire != null) resident.coldAt = -20;
                if (time >= resident.nextShiver)
                {
                    resident.nextShiver = time + Between(10, 23);
                    if (!busy && fire == null && weather.NextDouble() < .66 + .20 * weatherWeights.z)
                        resident.coldAt = time;
                }
                string face = warming ? FacingFire(ToScreen((Vector2)fire.position - resident.at)) : resident.facing;
                if (warming)
                    SetDrawing(resident.figure, resident.winter.Find("Warm" + face).At(resident.waitAtFire - 2.8f));
                else if (!busy && time - resident.coldAt < 1.1f)
                    SetDrawing(resident.figure, resident.winter.Find("Cold" + face).At(time - resident.coldAt));

                float whiteout = weatherWeights.y + weatherWeights.z * .90f + weatherWeights.w * .78f + weatherWeights.x * .42f;
                float obscured = local ? 0 : Ramp(48, 119, Vector2.Distance(feet, resident.at)) * whiteout;
                resident.figure.color = new Color(1, 1, 1, 1 - obscured);
                UpdateBreath(resident, time, face, obscured);
            }
        }

        private void UpdateBreath(Resident person, float time, string face, float obscured)
        {
            if (time >= person.nextBreath)
            {
                person.nextBreath = time + Between(2.8f, 6.2f);
                if (weather.NextDouble() < .76 + .16 * weatherWeights.z)
                {
                    bool wolf = IsMonsterDrawing(person.role);
                    bool side = face == "East" || face == "West";
                    float sign = face == "West" ? -1 : 1;
                    // The puff's first ink is seven pixels left of its canvas pivot.
                    float mouthX = side ? sign * (wolf ? 25 : 5) : face == "North" ? (wolf ? 11 : -3) : 0;
                    float mouthHeight = wolf ? (side ? 26 : face == "South" ? 17 : 36) : 23;
                    person.plumeOrigin = person.at + FromScreen(new Vector2(mouthX + sign * 7, 6 - mouthHeight));
                    person.drift = FromScreen(new Vector2(sign * (side ? 6 : 2) + 3 * weatherWeights.z, -4));
                    person.exhaleAt = time;
                    person.breath.flipX = sign < 0;
                    person.breath.sortingOrder = person.figure.sortingOrder + (face == "North" ? -1 : 1);
                }
            }
            float age = time - person.exhaleAt;
            person.breath.enabled = age >= 0 && age < exhale.length && obscured < .99f;
            if (!person.breath.enabled) return;
            SetDrawing(person.breath, exhale.At(age));
            person.breath.transform.SetLocalPositionAndRotation(World(person.plumeOrigin + person.drift * age)+DepthOffset(person.figure.sortingOrder+(face=="North"?-1:1)), upright);
            person.breath.sortingOrder = person.figure.sortingOrder + (face == "North" ? -1 : 1);
            person.breath.color = new Color(1, 1, 1, 1 - obscured);
        }
    }
}
