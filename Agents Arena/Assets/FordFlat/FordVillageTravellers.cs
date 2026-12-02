using System;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private Resident secondTraveller;
        private bool secondMoving;
        private float showTravellerUntil, lastSecondStep = -10, sharedLook;
        private SpriteRenderer travellerBadge;

        // Each identity keeps its civilian occupation and curse, even when the camera changes hands.
        private struct TravellerPose
        {
            public int job, runes;
            public bool marked, wolf;
            public float morph, gait, idle, actionAt;
            public Vector2 facing;
            public string heading;
            public Motion action;
        }
        private TravellerPose otherPose;

        private bool IsSecondTraveller(Resident resident) => resident != null && resident == secondTraveller;
        private bool ResidentIsWolf(Resident resident) => net && resident!=watchHunter ? NetActorWolf(resident) : resident != null &&
            (resident == localResident ? wolfForm : IsSecondTraveller(resident) ? otherPose.wolf : IsWatchHunter(resident) && hunterIsWolf);

        private string SecondTravellerSummary
        {
            get
            {
                if (secondTraveller == null) return "";
                string held = ItemName(Owner(secondTraveller).bag.Equipped);
                string state = ResidentFallen(secondTraveller) ? "погиб" : IsWoundedResident(secondTraveller) ? "ранен" :
                    IsSnaredResident(secondTraveller) ? "в путах" : string.IsNullOrEmpty(held) ? "свободные руки" : held;
                return "Спутник · " + state;
            }
        }

        private TravellerPose CaptureTraveller() => new TravellerPose { job = profession, runes = runeCount,
            marked = carriesWolfMark, wolf = wolfForm, morph = morph, gait = gaitTime, idle = idleTime,
            facing = worldHeading, heading = heading, action = action, actionAt = actionStart };

        private void ChangeTraveller()
        {
            var outgoing = CaptureTraveller();
            localResident.at = feet;
            localResident.facing = heading;
            (localResident, secondTraveller) = (secondTraveller, localResident);
            player = localResident.figure;
            feet = localResident.at;
            profession = otherPose.job; runeCount = otherPose.runes; carriesWolfMark = otherPose.marked;
            wolfForm = otherPose.wolf; morph = otherPose.morph; gaitTime = otherPose.gait; idleTime = otherPose.idle;
            worldHeading = otherPose.facing; heading = otherPose.heading; action = otherPose.action; actionStart = otherPose.actionAt;
            otherPose = outgoing;
        }

        private void WithSecondTraveller(Action command)
        {
            if (secondTraveller == null) return;
            ChangeTraveller();
            try { command(); }
            finally { ChangeTraveller(); }
        }

        private void ClearCompanionRunes()
        {
            otherPose.runes = 0;
            otherPose.wolf = false;
        }

        private void AddSecondTraveller()
        {
            Vector2 at = feet;
            for (int i = 0; i < 16; i++)
            {
                float angle = i * Mathf.PI / 8;
                var candidate = feet + 18 * new Vector2(Mathf.Cos(angle), Mathf.Sin(angle));
                if (!CanStand(candidate) || Vector2.Distance(WalkOnPaths(feet, candidate-feet), candidate) > .1f) continue;
                at = candidate; break;
            }
            int job = (profession + 1) % (Professions.Length - 1);
            var drawing = library[Professions[job]];
            var idle = drawing.Find("IdleSouth");
            var renderer = Place("Спутник", idle.frames[0], at, 0, false);
            secondTraveller = AddResident(drawing, renderer, idle, at);
            SeedTravellerBag(secondTraveller);
            otherPose = new TravellerPose { job = job, facing = Vector2.up, heading = "South" };
            PoseFigure(renderer, at);
        }

        private void UpdateTablePlayers(Keyboard keys)
        {
            if (keys == null || CraftOpen) return;
            if (keys.f3Key.wasPressedThisFrame)
            {
                if (WatchFinished || !WatchRunning || CouncilSpectating)
                    ReplayWatch(secondTraveller != null && (keys.shiftKey.isPressed || WatchFinished && rivalTraveller != null));
                return;
            }
            if (!keys.f2Key.wasPressedThisFrame || ChangingShape || WatchFinished) return;
            if (CouncilSpectating) { CycleCouncilObserver(); return; }
            if (secondTraveller != null && ResidentFallen(secondTraveller)) return;
            if (secondTraveller == null) AddSecondTraveller();
            ChangeTraveller();
            previousFeet = feet;
            trackedPose = null;
            FindStones();
            lastSecondStep = -10;
            sharedLook = 0;
            cameraVelocity = lead = leadVelocity = Vector2.zero;
            showTravellerUntil = Time.timeSinceLevelLoad + 1.15f;
            messageUntil = 0;
        }

        private Vector2 PartyCameraTarget(float dt)
        {
            if (CouncilSpectating) return ObservedSurvivor()?.at ?? feet;
            if (secondTraveller == null || ResidentFallen(secondTraveller)) return feet;
            Vector2 offset = ToScreen(secondTraveller.at-feet);
            bool together = Time.timeSinceLevelLoad-lastSecondStep < 2.4f &&
                Mathf.Abs(offset.x) < ViewHalf.x*1.28f && Mathf.Abs(offset.y) < ViewHalf.y*1.16f;
            sharedLook = Mathf.MoveTowards(sharedLook,together ? .5f : 0,dt*1.5f);
            return Vector2.Lerp(feet,secondTraveller.at,sharedLook);
        }

        private void MarkActiveTraveller(float time)
        {
            if (time >= showTravellerUntil)
            {
                if (travellerBadge) travellerBadge.enabled = false;
                return;
            }
            if (!travellerBadge) travellerBadge = Place("Знак ведущего",waxSeal,feet,0,false);
            float remaining = showTravellerUntil-time;
            travellerBadge.enabled = true;
            travellerBadge.color = new Color(1,.91f,.74f,Mathf.Clamp01(remaining*4));
            PoseFigure(travellerBadge,feet,39 + (1.15f-remaining)*3,1);
        }

        private void StepOtherTravellers(float time, float dt, Keyboard keys)
        {
            if (WatchRunning && watchHunter != null) StepWatchHunter(time, dt);
            secondMoving = false;
            if (secondTraveller == null) return;
            Vector2 input = Vector2.zero;
            if (keys != null && ResidentCanAct(secondTraveller))
            {
                if (keys.iKey.isPressed) input.y--;
                if (keys.kKey.isPressed) input.y++;
                if (keys.jKey.isPressed) input.x--;
                if (keys.lKey.isPressed) input.x++;
            }
            var was = secondTraveller.at;
            if (input != Vector2.zero)
            {
                otherPose.facing = FromScreen(input.normalized);
                var next = WalkOnPaths(was, otherPose.facing * ((otherPose.wolf ? 94 : 78) *
                    ResidentMovementScale(secondTraveller) * Mathf.Min(dt, .1f)));
                secondTraveller.at = next;
                if ((next-was).sqrMagnitude > .0001f) lastSecondStep = time;
            }
            secondMoving = (secondTraveller.at - was).sqrMagnitude > .0001f;
            otherPose.heading = secondTraveller.facing = FacingFire(ToScreen(otherPose.facing));
            otherPose.gait += Vector2.Distance(secondTraveller.at, was) / (otherPose.wolf ? 94 : 78);
            otherPose.idle += dt;
            var body = library[otherPose.wolf ? "Wolf" : Professions[otherPose.job]];
            secondTraveller.role = body;
            secondTraveller.winter = library[body.name + "Winter"];
            bool morphing = otherPose.wolf ? otherPose.morph < 1 : otherPose.morph > 0;
            if (morphing)
            {
                var clip = library[Professions[otherPose.job]].Find("Transform");
                otherPose.morph = Mathf.MoveTowards(otherPose.morph, otherPose.wolf ? 1 : 0, dt / clip.length);
                SetDrawing(secondTraveller.figure, clip.At(Mathf.Min(clip.length - .001f, clip.length * otherPose.morph)));
            }
            else
            {
                var gait = secondMoving ? (otherPose.wolf ? "Run" : "Walk") : "Idle";
                SetDrawing(secondTraveller.figure, body.Find(gait + otherPose.heading).At(secondMoving ? otherPose.gait : otherPose.idle));
            }
            PoseFigure(secondTraveller.figure, secondTraveller.at);
        }
    }
}
