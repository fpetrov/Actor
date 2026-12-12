#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using Stopwatch = System.Diagnostics.Stopwatch;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private void VerifyVoiceInterface(RoomProjectionCheck room)
        {
            MeasureCouncilBurst();
            var keys = InputSystem.AddDevice<Keyboard>();
            try
            {
                void KeyPress(Key key)
                {
                    InputSystem.QueueStateEvent(keys,new KeyboardState(key));
                    InputSystem.Update();
                    UpdateVoiceInput(keys,null,640,360,1);
                    InputSystem.QueueStateEvent(keys,new KeyboardState());
                    InputSystem.Update();
                }
                KeyPress(Key.Enter);
                foreach (char c in "Ёж <шёл> к реке") InputSystem.QueueTextEvent(keys,c);
                InputSystem.Update();
                room.Check(voicePage && HudConsumesInput && voiceText == "Ёж шёл к реке",
                    "Enter captures composed Cyrillic in an isolated plain-text draft");
                KeyPress(Key.Tab);
                KeyPress(Key.Tab);
                KeyPress(Key.Tab);
                room.Check(voiceMode == Voice.Aside && voiceTarget != localResident && voiceTarget != null,
                    "Tab selects a nearby listener for the personal mode");
                var chosen = voiceTarget;
                var saved = chosen.at;
                chosen.at = feet + Vector2.right * 900;
                KeyPress(Key.Enter);
                room.Check(voicePage && voiceTarget == chosen && voiceText.Length > 0,
                    "A stale private choice cannot be sent to another target or publicly");
                chosen.at = saved;
                KeyPress(Key.PageUp);
                int last = voiceReading;
                KeyPress(Key.LeftArrow);
                room.Check(voiceJournal && voiceReading == last - 1 && voiceText == "Ёж шёл к реке",
                    "The personal journal can open and page back without publishing a draft");
                KeyPress(Key.Escape);
                InputSystem.QueueTextEvent(keys,'Я');
                InputSystem.Update();
                room.Check(!voicePage && voiceText == "" && voiceKeys == null && voiceTarget == null,
                    "Closing the speech page discards the draft, key subscription and addressee");
                KeyPress(Key.Enter);
                KeyPress(Key.Tab);
                TypeVoiceLetter('Я');
                int received = PersonalSerial;
                var writer = Owner(localResident);
                bool originalWound = writer.wounded;
                writer.wounded = true;
                try
                {
                    KeyPress(Key.Enter);
                    room.Check(!voicePage && voiceText == "" && voiceMode == Voice.Whisper &&
                        PersonalSerial == received && MaySpeakOutside(Voice.Call),
                        "An injury discards a whisper without changing it into a public call");
                }
                finally { writer.wounded = originalWound; }
                KeyPress(Key.Enter);
                voiceRound--;
                UpdateVoiceInput(keys,null,640,360,1);
                room.Check(!voicePage && voiceWriter == null && voiceKeys == null,
                    "A new watch cannot inherit another writer's pen");
                float clock = timeOfDay;
                Vector2 before = feet;
                try
                {
                    timeOfDay = .46f;
                    feet = witchKeeper.counter;
                    KeyPress(Key.Enter);
                    room.Check(!voicePage && NearbyMarket() != null, "Enter at a counter stays with the market");
                    InputSystem.QueueStateEvent(keys,new KeyboardState(Key.LeftShift, Key.Enter));
                    InputSystem.Update();
                    UpdateVoiceInput(keys,null,640,360,1);
                    room.Check(voicePage, "Shift-Enter still allows talking at a counter");
                }
                finally { timeOfDay = clock; feet = before; }
            }
            finally
            {
                CloseVoicePage();
                InputSystem.RemoveDevice(keys);
            }

            var real = Book(localResident);
            var test = new Earshot();
            foreach (var row in real.lines)
                test.Hear(1,(Voice)(row.number % 4 + 1),row.speaker,null,row.name,
                    row.number % 3 == 0 ? "Проверь у мельницы. Я иду к реке." : "Кто со мной?");
            float now = Time.timeSinceLevelLoad;
            room.Check(test.lines.Count == 8 && PersonalSerial > 0, "Eight real authors available to the display");
            foreach (var size in new[] {new Vector2(560,310), new Vector2(640,360), new Vector2(967,541)})
            {
                ClearVoiceLabels();
                var displayed = new HashSet<int>();
                bool inside = true;
                for (int step = 0; step <= 18; ++step)
                {
                    LayoutVoiceLabels(test,size.x,size.y,size.y - 76,now + step);
                    for (int i = 0; i < voiceShown.Count; ++i)
                    {
                        var label = voiceShown[i];
                        var p = label.panel;
                        displayed.Add(label.row.number);
                        inside &= p.x >= 0 && p.xMax <= size.x && p.y >= 0 && p.yMax <= size.y - 76;
                        foreach (var line in label.letter.lines) inside &= HudMeasure(line) + 16 <= p.width;
                        for (int j = 0; j < i; ++j) inside &= !p.Overlaps(voiceShown[j].panel);
                    }
                }
                var r = new VoiceLayout(size.x,size.y,size.x == 560);
                inside &= r.page.x > 0 && r.page.yMax < size.y && !r.field.Overlaps(r.send) &&
                          !r.audience.Overlaps(r.history) && !r.close.Overlaps(r.Mode(3));
                room.Check(inside && displayed.Count == 8,
                    "All queued speech fits the HUD without collisions at " + size.x + " px, shown " + displayed.Count);
            }

            ClearVoiceLabels();
            test = new Earshot();
            var speaker = real.lines[1].speaker;
            test.Hear(1,Voice.Talk,speaker,null,"Путник","Один.");
            test.Hear(1,Voice.Talk,speaker,null,"Путник","Два.");
            LayoutVoiceLabels(test,640,360,284,now);
            room.Check(voiceShown.Count == 1 && voiceShown[0].row.number == 1, "One legible line per speaker");
            var original = netPoses[speaker];
            var wolf = original;
            wolf.wolf = true;
            wolf.morph = 1;
            netPoses[speaker] = wolf;
            LayoutVoiceLabels(test,640,360,284,now + .1f);
            room.Check(voiceShown.Count == 1 && !voiceShown[0].anchored,
                       "Labels detach from a changed form without identifying the beast");
            netPoses[speaker] = original;
            LayoutVoiceLabels(test,640,360,284,now + 4);
            room.Check(voiceShown.Count == 1 && voiceShown[0].row.number == 2, "A second line waits for reading time");
            LayoutVoiceLabels(test,640,360,284,now + 10);
            room.Check(voiceShown.Count == 0, "Old speech leaves the map");
            var letter = WrapHearthLetter(new CouncilLetter(),new string('Ш',LocalLetters),157);
            room.Check(letter.widest <= 157 && string.Concat(letter.lines).Length == LocalLetters,
                "A maximum-length unbroken Cyrillic word wraps without losing glyphs");

            ClearVoiceLabels();
            test = new Earshot();
            test.Hear(1,Voice.Talk,speaker,null,"Путник","Ты где?");
            test.Hear(1,Voice.Call,real.lines[2].speaker,null,"Ткач","Я здесь!");
            LayoutVoiceLabels(test,967,541,465,now);
            bool callFirst = voiceShown.Count == 2 && voiceShown[0].row.number == 2;
            LayoutVoiceLabels(test,967,541,465,now + .02f);
            room.Check(callFirst && voiceShown.Count == 2 && voiceShown[0].row.number == 2,
                "The first visible order survives the next repaint despite differing receipt order");
            LayoutVoiceLabels(test,967,541,40,now + .5f);
            room.Check(voiceShown.Count == 0 && voicePanelOrder.Count == 2,
                "A closed reading area temporarily hides both letters");
            LayoutVoiceLabels(test,967,541,465,now + 5);
            LayoutVoiceLabels(test,967,541,465,now + 8);
            room.Check(voiceShown.Count == 2 && voiceShown[0].row.number == 2,
                "Time spent hidden cannot consume the rest of the reading interval");
            LayoutVoiceLabels(test,967,541,465,now + 9);
            room.Check(voicePanelOrder.Count == 0 && voiceShown.Count == 0,
                "Both short letters expire after four visible seconds");

            ClearVoiceLabels();
            LayoutVoiceLabels(test,967,541,465,now);
            LayoutVoiceLabels(test,967,541,40,now + .5f);
            LayoutVoiceLabels(test,967,541,465,now + 27);
            room.Check(voicePanelOrder.Count == 0 && voiceLabels.Count == 0 && voiceShown.Count == 0,
                "Long pauses cannot bring obsolete letters back onto the map");

            ClearVoiceLabels();
            LayoutVoiceLabels(test,967,541,465,now);
            voiceLayoutFrame -= 2;
            LayoutVoiceLabels(test,967,541,465,now + 6);
            room.Check(voiceShown.Count == 2 && voiceShown[0].readingLeft >= 3.89f,
                "A different full-screen activity skips the HUD without consuming the letters");
            LayoutVoiceLabels(test,640,360,284,now + 6.1f);
            bool fits = voiceShown.Count > 0;
            foreach (var shown in voiceShown)
                fits &= shown.panel.xMin >= 0 && shown.panel.xMax <= 640 && shown.panel.yMax <= 284;
            room.Check(fits, "A prior placement cannot escape the resized reading area");

            ClearVoiceLabels();
            test = new Earshot();
            const string warning = "Кто видел путника у алтарей? На площади спорят, кто последним брал руну.";
            foreach (var row in real.lines)
                test.Hear(1,Voice.Call,row.speaker,null,row.name,warning);
            var continuous = new int[test.lines.Count];
            var longest = new int[test.lines.Count];
            bool separate = true;
            for (int step = 0; step < 260; ++step)
            {
                LayoutVoiceLabels(test,640,360,284,now + .1f * step);
                int visibleMask = 0;
                for (int i = 0; i < voiceShown.Count; ++i)
                {
                    var label = voiceShown[i];
                    visibleMask |= 1 << (label.row.number - 1);
                    for (int j = 0; j < i; ++j)
                        separate &= !label.panel.Overlaps(voiceShown[j].panel);
                }
                for (int i = 0; i < longest.Length; ++i)
                {
                    continuous[i] = (visibleMask & (1 << i)) == 0 ? 0 : continuous[i] + 1;
                    longest[i] = Math.Max(longest[i],continuous[i]);
                }
            }
            bool enoughTime = Array.TrueForAll(longest,x => x >= 67);
            room.Check(separate && enoughTime, "Every simultaneous warning gets at least 6.7 consecutive seconds. " +
                "Longest intervals in tenths " + string.Join(",",longest));

            ClearVoiceLabels();
            LayoutVoiceLabels(real,640,360,284,now);
            const int frames = 512;
            var samples = new long[frames];
            using var counter = new AllocationProbe();
            int allocated = 0;
            int visible = 0;
            for (int i = 0; i < frames; ++i)
            {
                counter.Start();
                long t = Stopwatch.GetTimestamp();
                LayoutVoiceLabels(real,640,360,284,now);
                samples[i] = Stopwatch.GetTimestamp() - t;
                allocated += counter.End();
                visible += voiceShown.Count;
            }
            Array.Sort(samples);
            double Us(int q) => samples[frames*q/100] * 1000000.0 / Stopwatch.Frequency;
            Debug.Log(FormattableString.Invariant($"VIGIL_LABELS frames={frames} visible={visible} p50us={Us(50):F3} p95us={Us(95):F3} p99us={Us(99):F3} allocated={allocated}"));
            room.Check(visible >= frames && allocated == 0, "Warmed bubble layout avoids per-frame managed allocation");
            ClearVoiceLabels();
        }

        // Fixed geometry isolates the lettering and collision search from
        // the scale of the editor's scene camera on a particular machine.
        private void MeasureCouncilBurst()
        {
            var samples = new [] {
                "Под подозрением — Марта",
                "Я видел, как у мельницы Лев взял руну. Кто ещё был рядом? Я не уверен, что это был он.",
                new string('Ш',MeetingLetters) };
            foreach (var size in new [] { new Vector2(560,310),new Vector2(640,360),new Vector2(960,540) })
            {
                float bottom = size.y - (size.x == 560 ? 90 : 71);
                var center = new Vector2(size.x * .5f,(bottom+43)*.5f);
                voiceFaces.Clear();
                councilHeads.Clear();
                voiceFaces.Add(new Rect(center.x-15,center.y-20,30,40));
                for (int i=0; i<8; i++)
                {
                    float angle = i * Mathf.PI / 4;
                    var point = center + new Vector2(92*Mathf.Cos(angle),55*Mathf.Sin(angle));
                    councilHeads[residents[i]] = point;
                    voiceFaces.Add(new Rect(point.x-11,point.y-3,22,29));
                }
                foreach (string sample in samples)
                {
                    int overlaps=0, clipped=0, duplicate=0, last=0;
                    var test = new Earshot();
                    var seen = new HashSet<int>();
                    for (int i=0; i<8; ++i)
                        test.Hear(councilLastDay,Voice.Council,residents[i],null,"Аксинья",sample);
                    test.Hear(councilLastDay,Voice.Talk,residents[0],null,"Аксинья","Вне схода.");
                    float start=Time.timeSinceLevelLoad;
                    for (int step=0; step<60; step++)
                    {
                        SyncVoiceLabels(test,start + step,true);
                        voiceShown.Clear();
                        AdmitVoiceLabels(size.x,size.y,bottom);
                        if (step==0 && (QueuedCouncilLines(test)!=8-voiceShown.Count ||
                                        QueuedCouncilLines(Book(localResident))!=0))
                            throw new InvalidOperationException("Pending line count crossed the current journal");
                        for (int i=0; i<voiceShown.Count; i++)
                        {
                            var label=voiceShown[i];
                            var p=label.panel;
                            if (seen.Add(label.row.number)) last=step;
                            if (!label.anchored || label.row.mode!=Voice.Council || p.y<43 || p.yMax>bottom ||
                                p.x<4 || p.xMax>size.x-4) clipped++;
                            for (int j=0; j<i; j++)
                            {
                                if (p.Overlaps(voiceShown[j].panel)) overlaps++;
                                if (label.row.speaker==voiceShown[j].row.speaker) duplicate++;
                            }
                        }
                    }
                    Debug.Log($"VIGIL_COUNCIL_BURST w={size.x} letters={sample.Length} seen={seen.Count} " +
                        $"overlaps={overlaps} clipped={clipped} duplicate={duplicate} last={last}");
                    if (seen.Count!=8 || overlaps+clipped+duplicate!=0 || QueuedCouncilLines(test)!=0)
                        throw new InvalidOperationException("Unreadable or out-of-scope meeting lines");
                }
            }
            var consecutive=new Earshot();
            var author=residents[0];
            consecutive.Hear(councilLastDay,Voice.Council,author,null,"Сосед","Сначала это.");
            consecutive.Hear(councilLastDay,Voice.Council,author,null,"Сосед","Затем это.");
            float when=Time.timeSinceLevelLoad;
            for (int turn=0; turn<2; turn++)
            {
                SyncVoiceLabels(consecutive,when+turn*5,true);
                voiceShown.Clear();
                AdmitVoiceLabels(960,540,469);
                if (voiceShown.Count!=1 || voiceShown[0].row.number!=turn+1)
                    throw new InvalidOperationException("A second council line covered the first");
            }
            SyncVoiceLabels(consecutive,when+6);
            if (voiceLabels.Count!=0) throw new InvalidOperationException("Council bubbles followed a player outside");
            voiceFaces.Clear();
            councilHeads.Clear();
            ClearVoiceLabels();
        }
    }
}
#endif
