using UnityEngine;
using VA = Actor.Protocol.Vigil.V1;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private static readonly Voice[] StreetVoices = {Voice.Talk, Voice.Whisper, Voice.Call, Voice.Aside};
        private static string VoiceCode(Voice mode) => mode switch
        {
            Voice.Talk => "talk", Voice.Whisper => "whisper", Voice.Call => "call", Voice.Aside => "aside",
            Voice.Council => "council", Voice.SeenRune => "sight_rune", Voice.SeenChange => "sight_change",
            Voice.SeenAttack => "sight_attack", Voice.UnknownBeast => "sight_beast",
            Voice.MirrorMarked => "sight_marked", Voice.MirrorClear => "sight_clear",
            Voice.MirrorVeiled => "sight_veiled", _ => ""
        };
        private static Voice OutsideMode(string mode) => mode switch
        {
            "talk" => Voice.Talk, "whisper" => Voice.Whisper, "call" => Voice.Call, "aside" => Voice.Aside, _ => 0
        };

        private int PersonalSerial
        {
            get
            {
                if (localResident == null || !WatchRunning || ResidentFallen(localResident) ||
                    !ears.TryGetValue(localResident, out var book)) return 0;
                for (int i = book.lines.Count - 1; i >= 0; --i)
                    if (book.lines[i].speaker != localResident) return book.lines[i].number;
                return 0;
            }
        }
        private bool OutsideReady => WatchRunning && !CouncilActive && Listening(localResident) &&
            Time.timeSinceLevelLoad >= Book(localResident).ready &&
            (MaySpeakOutside(Voice.Talk) || MaySpeakOutside(Voice.Call));

        private VA.Earshot VigilEarshot(float now)
        {
            var book = Book(localResident);
            var result = new VA.Earshot {Self = NetResidentId(localResident), Cooldown = NetLeft(book.ready, now)};
            foreach (var person in residents)
                if (NetIsHuman(person))
                    result.Participants.Add(new VA.Participant {Ref = NetResidentId(person), Name = VillageName(person)});
            if (MeetingsHeard) result.Channels.Add("council");
            if (LocalHeard)
            {
                foreach (Voice mode in StreetVoices)
                {
                    if (mode == Voice.Aside && !PersonalHeard) continue;
                    result.Channels.Add(VoiceCode(mode));
                    if (now >= book.ready && MaySpeakOutside(mode)) result.Available.Add(VoiceCode(mode));
                }
            }
            foreach (var entry in book.lines)
                result.Recent.Add(new VA.Percept
                {
                    Number = entry.number, Day = entry.day, Age = Mathf.Max(0, now - entry.at),
                    Kind = VoiceCode(entry.mode), Person = NetResidentId(entry.speaker),
                    Name = entry.name, Words = entry.words, Target = NetResidentId(entry.target)
                });
            return result;
        }
    }
}
