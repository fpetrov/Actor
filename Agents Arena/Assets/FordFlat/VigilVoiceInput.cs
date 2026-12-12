using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // A single composer has explicit ownership. Changing the traveller,
        // night, room or ceremony must never post the previous author's draft.
        private bool voicePage, voiceJournal, voicePhone, voiceNight;
        private int voiceDay, voiceRound, voiceReading;
        private Resident voiceWriter, voiceTarget;
        private Keyboard voiceKeys;
        private string voiceText = "";
        private Voice voiceMode = Voice.Talk;
        private float voiceWarning;
        private readonly List<Resident> voiceChoices = new(8);

        private static Rect VoiceTab() => new(67, 47, 64, MobileTouchActive ? 34 : 28);

        private readonly struct VoiceLayout
        {
            internal readonly Rect page, close, audience, history, field, send, prev, next, article, hint, write;
            private readonly int stride, row;
            internal VoiceLayout(float w, float h, bool phone)
            {
                row = phone ? 32 : 22;
                float span = Mathf.Min(Mathf.Floor(w - 12), phone ? 472 : 444);
                int height = 3 * row + 38;
                page = new Rect(Mathf.Floor((w - span) / 2), Mathf.Floor(h - height - 7), span, height);
                float x = page.x + 7, y = page.y + 6, width = span - 14;
                close = new Rect(x + width - row, y, row, row);
                write = new Rect(close.x - 76, y, 73, row);
                stride = Mathf.FloorToInt((width - row - 3) / 4);
                y += row + 3;
                audience = new Rect(x, y, width - 119, row);
                history = new Rect(audience.xMax + 3, y, 116, row);
                y += row + 3;
                field = new Rect(x, y, width - 78, row);
                send = new Rect(field.xMax + 3, y, 75, row);
                hint = new Rect(x+2, field.yMax+2, width-4, 16);
                prev = new Rect(x, page.y + 6, row, row);
                next = new Rect(x + row + 3, page.y + 6, row, row);
                article = new Rect(x + 3, audience.y, width - 6, page.yMax - audience.y - 5);
            }

            internal Rect Mode(int index) => new(page.x + 7 + index * stride, page.y + 6, stride - 3, row);
        }

        private bool CanWriteVoice => MaySpeakOutside(Voice.Talk) || MaySpeakOutside(Voice.Call);

        private void OpenVoicePage(Keyboard keys)
        {
            CloseVoicePage();
            voiceWriter = localResident;
            voiceDay = watchDay;
            voiceRound = netRound;
            voiceNight = MoonIsUp;
            voicePage = true;
            voiceMode = MaySpeakOutside(Voice.Talk) ? Voice.Talk : Voice.Call;
            voiceReading = Book(localResident).serial;
            voiceJournal = !CanWriteVoice;
            if (keys != null && !MobileTouchActive)
            {
                voiceKeys = keys;
                voiceKeys.onTextInput += TypeVoiceLetter;
            }
        }

        private void CloseVoicePage()
        {
            if (!voicePage) return;
            if (voicePhone) ClosePhoneKeyboard();
            if (voiceKeys != null) voiceKeys.onTextInput -= TypeVoiceLetter;
            voiceKeys = null;
            voicePhone = voiceJournal = voicePage = false;
            voiceWriter = voiceTarget = null;
            voiceChoices.Clear();
            voiceText = "";
            voiceWarning = 0;
            hudClosedOn = Time.frameCount;
        }

        private void TypeVoiceLetter(char c)
        {
            if (!voicePage || voiceJournal || voiceText.Length >= LocalLetters || char.IsControl(c) ||
                c == '<' || c == '>') return;
            LoadLettering();
            if (glyphs.ContainsKey(c)) voiceText += c;
        }

        private void CycleListener(int direction)
        {
            voiceChoices.Clear();
            if (voiceMode != Voice.Aside) voiceChoices.Add(null);
            foreach (var person in residents)
            {
                if (!CanDirect(voiceMode, person)) continue;
                int pos = voiceChoices.Count;
                float d = (feet - person.at).sqrMagnitude;
                while (pos > 0 && voiceChoices[pos-1] != null &&
                       (feet - voiceChoices[pos-1].at).sqrMagnitude > d) --pos;
                voiceChoices.Insert(pos, person);
            }
            int count = voiceChoices.Count;
            if (count == 0) return;
            int index = voiceChoices.IndexOf(voiceTarget);
            voiceTarget = voiceChoices[index < 0 ? 0 : (index + direction + count) % count];
        }

        private void SetVoiceMode(Voice mode)
        {
            if (!MaySpeakOutside(mode)) return;
            voiceMode = mode;
            // A selection that moved out of reach stays selected and blocks
            // sending. Only an explicit user gesture may choose a new listener.
            if (mode == Voice.Aside && voiceTarget == null) CycleListener(1);
        }

        private void SubmitVoiceDraft()
        {
            if (string.IsNullOrWhiteSpace(voiceText)) { CloseVoicePage(); return; }
            if (voiceTarget != null && !CanDirect(voiceMode, voiceTarget) ||
                !SpeakOutside(voiceMode, NetResidentId(voiceTarget), voiceText))
            {
                voiceWarning = Time.unscaledTime + 1.7f;
                return;
            }
            CloseVoicePage();
        }

        private void BrowseHeard(VoiceLayout r, Keyboard keys, Vector2 press)
        {
            var book = Book(localResident);
            if (book.lines.Count == 0) return;
            int delta = keys?.leftArrowKey.wasPressedThisFrame == true || r.prev.Contains(press) ? -1 :
                keys?.rightArrowKey.wasPressedThisFrame == true || r.next.Contains(press) ? 1 : 0;
            voiceReading = Mathf.Clamp(voiceReading + delta, book.lines[0].number, book.serial);
        }

        private bool UpdateVoiceInput(Keyboard keys, Mouse mouse, float w, float h, float scale)
        {
            if (CouncilActive || CraftOpen || MarketOpen || hudHelp || !WatchRunning ||
                localResident == null || ResidentFallen(localResident) ||
                voicePage && (voiceWriter != localResident || voiceDay != watchDay ||
                              voiceRound != netRound || voiceNight != MoonIsUp ||
                              // Incapacitation leaves only a public call. Never
                              // increase the audience of an existing draft.
                              (!voiceJournal || voiceText.Length > 0) && !MaySpeakOutside(voiceMode)))
            {
                bool consume = voicePage;
                CloseVoicePage();
                return consume;
            }
            bool enter = keys?.enterKey.wasPressedThisFrame == true || keys?.numpadEnterKey.wasPressedThisFrame == true;
            bool click = mouse?.leftButton.wasPressedThisFrame == true;
            var point = click ? HudPoint(mouse.position.ReadValue(),scale) : Vector2.negativeInfinity;
            if (!voicePage)
            {
                if (!VoiceTab().Contains(point) &&
                    (!enter || !keys.shiftKey.isPressed && NearbyMarket() != null)) return false;
                OpenVoicePage(keys);
                return true;
            }
            if (voicePhone)
            {
                if (phoneKeyboard != null && phoneKeyboard.status == TouchScreenKeyboard.Status.Visible) return true;
                if (phoneKeyboard != null && phoneKeyboard.status == TouchScreenKeyboard.Status.Done)
                    voiceText = PhoneSpeechText(phoneKeyboard.text, LocalLetters);
                ClosePhoneKeyboard();
                voicePhone = false;
                return true;
            }

            var r = new VoiceLayout(w,h,MobileTouchActive);
            if (keys?.escapeKey.wasPressedThisFrame == true || keys?.f2Key.wasPressedThisFrame == true ||
                r.close.Contains(point) || click && !r.page.Contains(point))
            {
                CloseVoicePage();
                return true;
            }
            if (!CanWriteVoice) voiceJournal = true;
            if (voiceJournal)
            {
                if ((enter || r.write.Contains(point)) && CanWriteVoice) voiceJournal = false;
                else BrowseHeard(r,keys,point);
                return true;
            }

            if (r.history.Contains(point) || keys?.pageUpKey.wasPressedThisFrame == true)
            {
                voiceReading = Book(localResident).serial;
                voiceJournal = true;
            }
            else if (enter || r.send.Contains(point)) SubmitVoiceDraft();
            else if (r.field.Contains(point) && MobileTouchActive)
                voicePhone = OpenPhoneKeyboard(voiceText, "Слова путника", LocalLetters);
            else if (r.audience.Contains(point) || keys?.rightArrowKey.wasPressedThisFrame == true) CycleListener(1);
            else if (keys?.leftArrowKey.wasPressedThisFrame == true) CycleListener(-1);
            else if (keys?.tabKey.wasPressedThisFrame == true)
            {
                for (int step = 1; step <= StreetVoices.Length; ++step)
                {
                    Voice next = StreetVoices[((int)voiceMode - 1 + step) % StreetVoices.Length];
                    if (!MaySpeakOutside(next)) continue;
                    SetVoiceMode(next);
                    break;
                }
            }
            else if (keys?.backspaceKey.wasPressedThisFrame == true && voiceText.Length > 0)
                voiceText = voiceText.Substring(0,voiceText.Length - 1);
            else if (click)
                for (int i = 0; i < StreetVoices.Length; ++i)
                    if (r.Mode(i).Contains(point)) SetVoiceMode(StreetVoices[i]);
            return true;
        }
    }
}
