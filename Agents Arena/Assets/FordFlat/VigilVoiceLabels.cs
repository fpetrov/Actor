using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private sealed class VoiceLabel
        {
            public Heard row;
            public readonly CouncilLetter letter = new();
            public string heading, words, title;
            public float titleLimit, readingLeft;
            public bool started;
            public Rect panel;
            public Vector2 head;
            public bool anchored;
            public Vector2 placedAt;
            public bool placedWithAnchor;
            public float placementCost;
        }

        private readonly List<VoiceLabel> voiceLabels = new(Earshot.Limit);
        private readonly List<VoiceLabel> voiceShown = new(4);
        // Order of admission to the screen can differ from arrival order.
        private readonly List<VoiceLabel> voicePanelOrder = new(Earshot.Limit);
        private float voiceLayoutAt;
        private int voiceLayoutFrame;
        private readonly List<Rect> voiceFaces = new(32);
        private readonly List<Rect> nicknamePanels = new(8);
        private readonly Stack<VoiceLabel> voicePool = new(Earshot.Limit);
        private Resident voiceReader;
        private Earshot voiceRecord;
        private int voiceCouncilDay=-1;
        private int voiceCursor;

        private void ClearVoiceLabels()
        {
            voiceReader = null;
            voiceRecord = null;
            voiceCouncilDay = -1;
            voiceCursor = 0;
            foreach (var label in voiceLabels) RecycleLabel(label);
            voiceLabels.Clear();
            voiceShown.Clear();
        }

        private void RecycleLabel(VoiceLabel label)
        {
            if (label.started) voicePanelOrder.Remove(label);
            label.started = false;
            label.row = default;
            label.words = label.title = label.heading = label.letter.words = null;
            label.letter.lines.Clear();
            label.titleLimit = label.readingLeft = 0;
            voicePool.Push(label);
        }

        private void SyncVoiceLabels(Earshot book, float now, bool council = false)
        {
            int day = council ? councilLastDay : -1;
            if (voiceReader != localResident || voiceRecord != book || voiceCursor > book.serial ||
                voiceCouncilDay != day)
            {
                ClearVoiceLabels();
                voiceReader = localResident;
                voiceRecord = book;
                voiceCouncilDay = day;
            }
            // Only text that occupied a panel in the previous interval was
            // readable. A resize, the journal or moving faces can hide it.
            // Some overlays (crafting, council, help) skip the whole voice HUD.
            float elapsed = Time.frameCount - voiceLayoutFrame > 1 ? 0 : Mathf.Max(0,now - voiceLayoutAt);
            foreach (var label in voiceShown) label.readingLeft -= elapsed;
            voiceLayoutAt = now;
            voiceLayoutFrame = Time.frameCount;
            for (int i = voiceLabels.Count - 1; i >= 0; --i)
            {
                var label = voiceLabels[i];
                float age = now - label.row.at;
                // Bound stale, hidden panels even if a reader never closes the journal.
                bool fresh = council ? age < TalkSeconds : age < (label.started ? 26 : 18);
                if (fresh && (!label.started || label.readingLeft > 0)) continue;
                RecycleLabel(label);
                voiceLabels.RemoveAt(i);
            }
            if (voiceCursor == book.serial) return;
            foreach (var entry in book.lines)
            {
                if (entry.number <= voiceCursor || (entry.mode == Voice.Council) != council ||
                    (council ? entry.day != day : now - entry.at > 10)) continue;
                if (voiceLabels.Count >= Earshot.Limit)
                {
                    RecycleLabel(voiceLabels[0]);
                    voiceLabels.RemoveAt(0);
                }
                var label = voicePool.Count > 0 ? voicePool.Pop() : new VoiceLabel();
                label.row = entry;
                label.words = LetterText(entry);
                label.heading = council ? entry.name : LetterHeading(entry);
                voiceLabels.Add(label);
            }
            voiceCursor = book.serial;
        }

        private bool VisibleHead(Resident person, float w, float h, out Vector2 head, out Rect face)
        {
            head = default;
            face = default;
            if (person == null || !person.figure || !person.figure.enabled || ResidentFallen(person) ||
                NetGuest && person != localResident && !netInSight.Contains(person)) return false;
            var anchor = person.figure.transform.position;
            var top = CouncilScreenPoint(anchor + villageCamera.transform.up * 1.02f);
            if (top.z <= 0) return false;
            head = HudPoint(top,HudScale);
            if (head.x < 0 || head.x > w || head.y < -20 || head.y > h) return false;
            var baseAt = HudPoint(CouncilScreenPoint(anchor),HudScale);
            float size = Mathf.Max(12,baseAt.y - head.y);
            face = new Rect(head.x - size * .4f,head.y - 1,size * .8f,size * .95f);
            return true;
        }

        private bool CanShowTravellerNickname(Resident person) =>
            person != null && NetIsHuman(person) && !ResidentFallen(person) &&
            (person == localResident || netInSight.Contains(person)) &&
            !NetActorWolf(person) && !NetMorphing(person) && !IsBatFlying(person);

        private void DrawTravellerNicknames(float w, float h)
        {
            if (!NetGuest) return;
            foreach (var person in residents)
                if (CanShowTravellerNickname(person) && VisibleHead(person,w,h,out var head,out _) &&
                    (person == localResident || WatchSpectating || OpenSegment(feet,person.at)))
                    DrawTravellerNickname(VillageName(person),person == localResident,w,head);
        }

        private void DrawTravellerNickname(string nickname, bool own, float w, Vector2 head)
        {
            if (string.IsNullOrWhiteSpace(nickname)) return;
            string name = FitInk(nickname,116);
            float width = Mathf.Ceil(HudMeasure(name)) + 10;
            if (width > w - 8 || head.x < 0 || head.x > w) return;
            float x = Mathf.Round(Mathf.Clamp(head.x - width / 2,4,w - width - 4));
            var panel = new Rect(x,Mathf.Round(head.y) - 17,width,13);
            for (int lane = 0; lane < 3 && panel.y >= 4; ++lane)
            {
                bool overlaps = false;
                foreach (var other in nicknamePanels)
                    if (other.Overlaps(panel)) { overlaps = true; break; }
                if (!overlaps)
                {
                    HudPanel(panel);
                    HudCenter(panel.center.x,panel.y + 2,name,own ? HudJade : HudPaper);
                    nicknamePanels.Add(panel);
                    return;
                }
                panel.y -= 14;
            }
        }

        private void ProtectVoiceArea(float w, float h)
        {
            voiceFaces.Clear();
            foreach (var p in residents)
                if (VisibleHead(p,w,h,out _,out var face)) voiceFaces.Add(face);
            voiceFaces.AddRange(nicknamePanels);
            voiceFaces.Add(new Rect(0,40,135,44));
            voiceFaces.Add(new Rect(w/2-140,36,280,44));
            voiceFaces.Add(new Rect(w-108,45,108,64));
            if (!MobileTouchActive || voicePage) return;
            voiceFaces.Add(new Rect(0,h-142,122,142));
            voiceFaces.Add(new Rect(w-133,h-149,133,149));
        }

        private float VoicePlacementCost(Rect p, Vector2 head, bool anchored, float best)
        {
            var padded = new Rect(p.x-3,p.y-4,p.width+6,p.height+8);
            foreach (var drawn in voiceShown)
                if (padded.Overlaps(drawn.panel)) return float.PositiveInfinity;
            float dx = head.x-Mathf.Clamp(head.x,p.x+12,p.xMax-12);
            float dy = head.y-Mathf.Clamp(head.y,p.y,p.yMax);
            float cost = dx*dx + dy*dy + .04f*(p.center-head).sqrMagnitude;
            if (anchored && p.yMax > head.y) cost += 385;
            if (cost >= best) return cost;
            var tail = new Vector2(head.x - dx, head.y > p.center.y ? p.yMax + 3 : p.y - 3);
            foreach (var face in voiceFaces)
            {
                if (p.Overlaps(face)) cost += 95 * IntersectionArea(p,face);
                if (anchored && !face.Contains(head) &&
                    (face.Contains(Vector2.Lerp(tail,head,.33f)) ||
                     face.Contains(Vector2.Lerp(tail,head,.66f)))) cost += 12000;
                if (cost >= best) break;
            }
            return cost;
        }

        // Place whole panels. An overfull screen delays the next line.
        // Never pile two speakers' words on top of one another.
        private bool PlaceVoiceLabel(VoiceLabel label, float w, float h, float bottom)
        {
            bool council = label.row.mode == Voice.Council;
            float maxLine = Mathf.Clamp(Mathf.Floor(w * .29f), 157, 208);
            var letter = WrapHearthLetter(label.letter,label.words,maxLine);
            if (label.titleLimit != maxLine)
            {
                label.title = FitInk(label.heading,maxLine-21);
                label.titleLimit = maxLine;
            }
            float width = council ? Mathf.Max(letter.widest+12,HudMeasure(label.title)+27) :
                Mathf.Max(80,Mathf.Max(letter.widest+16,HudMeasure(label.title)+36));
            float height = (council ? 19 : 26) + letter.lines.Count*14;
            float top = council ? 43 : 42;
            if (height > bottom-top || width > w-10) return false;
            foreach (var drawn in voiceShown)
                if (drawn.row.speaker == label.row.speaker) return false;

            // Never follow the civilian speaker's label into a changed form.
            var person = label.row.speaker;
            Vector2 head = new(10,top+height+2);
            if (council)
                label.anchored = person != null && councilHeads.TryGetValue(person,out head);
            else label.anchored = label.row.mode < Voice.Council && person != null &&
                !ResidentIsWolf(person) && !NetMorphing(person) && !(person == localResident && ChangingShape) &&
                VisibleHead(person,w,h,out head,out _);
            if (!label.anchored) head = new Vector2(10,top+height+2);
            label.head = head;
            // Releasing a neighbour should not move the words being read.
            // Recheck visibility, collisions, framing and faces every time.
            Rect prior = label.panel;
            if (label.started && label.placedWithAnchor == label.anchored &&
                (label.placedAt - head).sqrMagnitude <= 36 &&
                prior.width == width && prior.height == height && prior.x >= 5 && prior.xMax <= w-5 &&
                prior.y >= top && prior.yMax <= bottom &&
                VoicePlacementCost(prior,head,label.anchored,float.PositiveInfinity) <=
                    Mathf.Min(42000,label.placementCost+385)) return true;
            float best = float.PositiveInfinity;
            var panel = new Rect();
            for (int iy = -2; iy <= 3; ++iy)
                for (int ix = -3; ix <= 3; ++ix)
                {
                    float x = Mathf.Clamp(head.x - width * .5f + ix*(width*.5f + 3),5,w-width-5);
                    float y = Mathf.Clamp(head.y - height - 7 + iy*(height*.5f + 4),top,bottom-height);
                    var p = new Rect(Mathf.Round(x),Mathf.Round(y),width,height);
                    float cost = VoicePlacementCost(p,head,label.anchored,best);
                    if (cost >= best) continue;
                    panel = p;
                    best = cost;
                }
            if (float.IsInfinity(best) || best > 42000) return false;
            label.panel = panel;
            label.placedAt = head;
            label.placedWithAnchor = label.anchored;
            label.placementCost = best;
            return true;
        }

        private void LayoutVoiceLabels(Earshot book, float w, float h, float bottom, float now, bool council = false)
        {
            SyncVoiceLabels(book,now,council);
            voiceShown.Clear();
            if (voiceLabels.Count == 0) return;
            if (council) ProtectFacesAndFire();
            else ProtectVoiceArea(w,h);
            AdmitVoiceLabels(w,h,bottom);
        }

        private void AdmitVoiceLabels(float w, float h, float bottom)
        {
            int cap = w < 640 ? 3 : 4;
            // Keep the order in which readers first saw these labels. A
            // waiting line may predate one already on screen. Inserting it
            // ahead of that line on the next frame can evict it immediately.
            foreach (var label in voicePanelOrder)
            {
                if (voiceShown.Count >= cap) return;
                if (PlaceVoiceLabel(label,w,h,bottom)) voiceShown.Add(label);
            }
            // Admit new warnings before other waiting lines.
            for (int pass = 0; pass < 2; ++pass)
                foreach (var label in voiceLabels)
                {
                    if (voiceShown.Count >= cap) return;
                    if (label.started || (label.row.mode == Voice.Call) != (pass == 0)
                        || !PlaceVoiceLabel(label,w,h,bottom)) continue;
                    label.started = true;
                    label.readingLeft = Mathf.Clamp(2.7f + label.words.Length*.058f,3.9f,7.4f);
                    voicePanelOrder.Add(label);
                    voiceShown.Add(label);
                }
        }

        private void DrawVoiceLabels(Earshot book, float w, float h, float bottom)
        {
            LayoutVoiceLabels(book,w,h,bottom,Time.timeSinceLevelLoad);
            foreach (var label in voiceShown)
            {
                if (!label.anchored) continue;
                var p = label.panel;
                Vector2 head = label.head;
                float x = Mathf.Round(Mathf.Clamp(head.x,p.x+11,p.xMax-11));
                float y = head.y > p.center.y ? p.yMax + 3 : p.y - 3;
                // Short stepped stitches link displaced labels to real heads.
                var start = new Vector2(x,y);
                int steps = Mathf.Min(28,Mathf.CeilToInt(Vector2.Distance(start,head)/4));
                for (int i = 1; i < steps; ++i)
                {
                    var point = Vector2.Lerp(start,head,(float)i/steps);
                    bool covered = false;
                    foreach (var face in voiceFaces)
                        if (face.Contains(point)) { covered = true; break; }
                    if (covered) continue;
                    Bar(Mathf.Round(point.x),Mathf.Round(point.y),2,2,HudInk);
                    Bar(Mathf.Round(point.x),Mathf.Round(point.y),1,1,VoiceTint(label.row.mode));
                }
                Diamond(Mathf.Round(head.x),Mathf.Round(head.y)-2,VoiceTint(label.row.mode));
            }
            foreach (var label in voiceShown)
            {
                var p = label.panel;
                Voice mode = label.row.mode;
                VoiceFrame(mode,p);
                if (label.anchored)
                {
                    bool above = label.head.y > p.center.y;
                    float x = Mathf.Round(Mathf.Clamp(label.head.x,p.x+11,p.xMax-11));
                    VoiceTile(mode,new Rect(x-5,above ? p.yMax-3 : p.y-5,11,8),20,above ? 0 : 10,11,8);
                }
                VoiceSeal(mode,p.x+6,p.y+4);
                HudText(p.x+25,p.y+4,label.title,VoiceTint(mode));
                for (int i = 0; i < label.letter.lines.Count; ++i)
                    HudText(p.x+8,p.y+19+i*14,label.letter.lines[i],HudPaper);
            }
        }
    }
}
