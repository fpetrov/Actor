using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private static Texture2D voiceAtlas;
        private readonly CouncilLetter journalLetter = new();
        private static string ModeTitle(Voice mode) => mode switch
        {
            Voice.Talk => "Речь", Voice.Whisper => "Шёпот", Voice.Call => "Крик",
            Voice.Aside => "Лично", Voice.Council => "Сход",
            Voice.MirrorMarked or Voice.MirrorClear or Voice.MirrorVeiled => "Стекло личины",
            _ => "На ваших глазах"
        };

        private static Color VoiceTint(Voice mode) => mode switch
        {
            Voice.Whisper => new Color32(172,206,168,255),
            Voice.Call => new Color32(255,172,104,255),
            Voice.Aside => new Color32(220,190,208,255),
            _ => new Color32(239,196,130,255)
        };

        private static void VoiceTile(Voice mode, Rect dest, float u, float v, float width, float height)
        {
            if (!voiceAtlas)
                voiceAtlas = Resources.Load<Texture2D>(HearthArt + (QualitySettings.activeColorSpace == ColorSpace.Linear
                    ? "VoicesLinear" : "Voices"));
            int band = mode >= Voice.Council ? 0 : (int)mode - 1;
            GUI.DrawTextureWithTexCoords(dest,voiceAtlas,
                new Rect(u / 48, 1 - (band * 20 + v + height) / 80, width / 48, height / 80));
        }

        private static void VoiceSeal(Voice mode, float x, float y)
        {
            if (mode == Voice.Council) { DrawCouncilStamp(1,x-2,y-2); return; }
            if (mode > Voice.Council) { DrawFitting("Focus",x-3,y-2); return; }
            VoiceTile(mode,new Rect(x,y,16,16),32,2,16,16);
        }

        private static void VoiceFrame(Voice mode, Rect p)
        {
            for (int i = 0; i < 3; ++i)
            {
                float y = i == 0 ? p.y : i == 1 ? p.y + 6 : p.yMax - 6;
                float h = i == 1 ? p.height - 12 : 6;
                float v = i == 0 ? 0 : i == 1 ? 6 : 14;
                float height = i == 1 ? 8 : 6;
                VoiceTile(mode,new Rect(p.x,y,6,h),0,v,6,height);
                VoiceTile(mode,new Rect(p.x + 6,y,p.width - 12,h),6,v,8,height);
                VoiceTile(mode,new Rect(p.xMax - 6,y,6,h),14,v,6,height);
            }
        }

        private static void VoiceKey(Rect p, string caption, Vector2 pointer, bool enabled = true)
        {
            HudPanel(p);
            if (enabled && p.Contains(pointer)) Bar(p.x+3,p.y+3,p.width-6,p.height-6,HudLeather);
            HudCenter(Mathf.Floor(p.center.x),Mathf.Floor(p.center.y)-8,FitInk(caption,p.width-6),
                enabled ? HudPaper : HudMuted);
        }

        private string LetterHeading(Heard row, bool council)
        {
            if (row.mode > Voice.Council) return ModeTitle(row.mode);
            string author = row.speaker == localResident ? "Вы" : council ? row.name : "Голос рядом";
            if (row.target != null)
                author += " › " + (row.target == localResident ? "вам" : council ? VillageName(row.target) : "собеседнику");
            return author;
        }

        private static string LetterText(Heard row, bool council)
        {
            string witness = council ? row.name : "Кто-то";
            return row.mode switch
            {
                Voice.SeenChange => witness + " принял облик чудовища.",
                Voice.SeenRune => witness + " снял руну у алтаря.",
                Voice.SeenAttack => witness + " напал в облике чудовища.",
                Voice.UnknownBeast => "Нападение зверя. Лица не видно.",
                Voice.MirrorMarked => council ? row.name + " · на отражении звериная метка." : "В отражении видна звериная метка.",
                Voice.MirrorClear => council ? row.name + " · в стекле человеческое отражение." : "В стекле человеческое отражение.",
                Voice.MirrorVeiled => "В стекле звериный след. Лица не видно.",
                _ => row.words
            };
        }

        private void DrawVigilVoices(float w, float h, Vector2 pointer)
        {
            var layout = new VoiceLayout(w,h,MobileTouchActive);
            var tab = VoiceTab();
            var book = Book(localResident);
            float bottom = voicePage ? layout.page.y - 5 : h - 76;
#if UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN
            if (voiceTrace != null && NetGuest) MeasureVoiceLabels(book,w,h,bottom);
            else
#endif
                DrawVoiceLabels(book,w,h,bottom);
            HudPanel(tab);
            VoiceSeal(Voice.Talk,tab.x+5,tab.center.y-7);
            bool trading = !MobileTouchActive && !voicePage && NearbyMarket() != null;
            HudText(tab.x+24,tab.center.y-8,MobileTouchActive || trading ? "Речь" : "Enter",HudPaper);
            if (book.lines.Count > 0 && Time.timeSinceLevelLoad - book.lines[^1].at < 6)
                Diamond(tab.xMax-5,tab.y+3,VoiceTint(book.lines[^1].mode));
            if (!voicePage && tab.Contains(pointer))
                Hover("Разговор",trading ? "Shift + Enter   Говорить у прилавка" :
                    "Enter   Говорить рядом или прочесть услышанное");
            if (!voicePage) return;
            HudPanel(layout.page);
            VoiceKey(layout.close,"×",pointer);
            if (voiceJournal) DrawHeardPage(layout,book,pointer);
            else DrawSpeechDraft(layout,book,pointer);
        }

        private void DrawHeardPage(VoiceLayout r, Earshot book, Vector2 pointer, bool council = false)
        {
            bool any = book.lines.Count > 0;
            int index = any ? Mathf.Clamp(voiceReading - book.lines[0].number,0,book.lines.Count - 1) : 0;
            VoiceKey(r.prev,"‹",pointer,index > 0);
            VoiceKey(r.next,"›",pointer,index + 1 < book.lines.Count);
            if (council) VoiceKey(r.write,"К сходу",pointer);
            else if (CanWriteVoice) VoiceKey(r.write,"К речи",pointer);
            float x = r.next.xMax + 8, y = r.next.center.y - 8;
            if (!any)
            {
                HudText(x,y,"Услышано",HudGold);
                HudText(r.article.x,r.article.y+4,"Пока тихо",HudMuted);
                return;
            }
            var entry = book.lines[index];
            VoiceSeal(entry.mode,x,y);
            string title = entry.mode > Voice.Council ? ModeTitle(entry.mode) :
                ModeTitle(entry.mode) + " · " + LetterHeading(entry, council);
            HudText(x+23,y,FitInk(title,r.write.x-x-29),VoiceTint(entry.mode));
            var letter = WrapHearthLetter(journalLetter,LetterText(entry, council),r.article.width);
            for (int i = 0; i < letter.lines.Count; ++i)
                HudText(r.article.x,r.article.y+2+i*15,letter.lines[i],HudPaper);
            var footer = "День " + entry.day + "    " + (index + 1) + " / " + book.lines.Count;
            if (letter.lines.Count * 15 + 18 <= r.article.height)
                HudText(r.article.x,r.article.yMax-17,footer,HudMuted);
        }

        private void DrawSpeechDraft(VoiceLayout r, Earshot book, Vector2 pointer)
        {
            for (int i = 0; i < StreetVoices.Length; ++i)
            {
                var mode = StreetVoices[i];
                var p = r.Mode(i);
                bool enabled = MaySpeakOutside(mode);
                if (voiceMode == mode) VoiceFrame(mode,p);
                else HudPanel(p);
                var left = Mathf.Floor(p.center.x - (HudMeasure(ModeTitle(mode)) + 19) / 2);
                if (enabled) VoiceSeal(mode,left,p.center.y-8);
                HudText(enabled ? left+19 : left+10,p.center.y-8,ModeTitle(mode),enabled ? VoiceTint(mode) : HudRim);
            }
            bool found = voiceTarget == null ? voiceMode != Voice.Aside : CanDirect(voiceMode,voiceTarget);
            string audience = voiceTarget == null
                ? voiceMode == Voice.Aside ? "Выбрать собеседника" : "Всем рядом"
                : TradeNames[CouncilTrade(voiceTarget)];
            VoiceKey(r.audience,"‹   " + audience + "   ›",pointer);
            VoiceKey(r.history,"Услышано " + book.lines.Count,pointer);
            VoiceFrame(voiceMode,r.field);
            string words = voiceText.Length == 0 ? MobileTouchActive ? "Нажмите, чтобы написать" : "Что скажете?" : voiceText;
            if (HudMeasure(words) > r.field.width-24)
            {
                int cut = words.Length;
                float remaining = r.field.width - HudMeasure("…") - 24;
                while (cut > 0 && remaining >= lettering.widths[Glyph(words[cut-1])])
                    remaining -= lettering.widths[Glyph(words[--cut])];
                words = "…" + words.Substring(cut);
            }
            HudText(r.field.x+7,r.field.center.y-8,words,voiceText.Length == 0 ? HudMuted : HudPaper);
            if (!MobileTouchActive && Time.unscaledTime % 1 < .62f)
                Bar(r.field.x+7+(voiceText.Length == 0 ? 0 : HudMeasure(words)+1),r.field.center.y-5,1,11,VoiceTint(voiceMode));
            int wait = Mathf.CeilToInt(NetLeft(book.ready,Time.timeSinceLevelLoad));
            VoiceKey(r.send,wait > 0 ? wait + " с" : "Сказать",pointer,found && wait == 0);
            string hint = !found ? "Подойдите ближе или выберите другого" :
                Time.unscaledTime < voiceWarning ? "Подождите или измените реплику" :
                voiceMode == Voice.Aside ? "Только вдвоём" :
                voiceMode == Voice.Whisper ? "Шёпот можно подслушать" :
                voiceMode == Voice.Call ? "Крик услышат издалека" : "Услышат все рядом";
            const string keys = "  ·  Tab — голос   ‹ › — кому";
            if (!MobileTouchActive && found && Time.unscaledTime >= voiceWarning &&
                HudMeasure(hint) + HudMeasure(keys) <= r.hint.width - 49) hint += keys;
            HudText(r.hint.x,r.hint.y,FitInk(hint,r.hint.width-49),HudMuted);
            HudText(r.hint.xMax-42,r.hint.y,voiceText.Length + "/" + LocalLetters,HudGold);
        }
    }
}
