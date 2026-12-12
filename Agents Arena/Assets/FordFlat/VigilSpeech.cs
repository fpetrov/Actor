using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        [Flags]
        private enum Channels : byte
        {
            Meeting = 1, Local = 2, Together = Meeting | Local, Personal = 4, All = Together | Personal
        }

        // Never use a global message number. Even its gaps would allow a
        // distant player to count a private exchange. A book belongs to one
        // resident in one watch, including when two travellers share a screen.
        private readonly struct Heard
        {
            public readonly int number, day;
            public readonly float at;
            public readonly Voice mode;
            public readonly Resident speaker, target;
            public readonly string name, words;
            public Heard(int id, int day, float at, Voice mode, Resident speaker, Resident target,
                         string name, string words)
            {
                number = id;
                this.day = day;
                this.at = at;
                this.mode = mode;
                this.speaker = speaker;
                this.target = target;
                this.name = name;
                this.words = words;
            }
        }

        private sealed class Earshot
        {
            internal const int Limit = 24;
            internal readonly List<Heard> lines = new(Limit);
            internal int serial, written;
            internal float ready;
            internal string last;
            internal float repeatAfter;
            internal void Add(Heard row)
            {
                if (row.number <= serial) return;
                if (lines.Count == Limit) lines.RemoveAt(0);
                lines.Add(row);
                serial = row.number;
            }

            internal void Hear(int day, Voice mode, Resident speaker, Resident target, string name, string words)
            {
                Add(new Heard(serial + 1, day, Time.timeSinceLevelLoad, mode, speaker, target, name, words));
            }
        }

        private readonly Dictionary<Resident, Earshot> ears = new();
        private Channels channels = Channels.All;
        private const int LocalLetters = 80, MeetingLetters = 90;
        private const float RepeatSeconds = 12, MeetingDisplaySeconds = 5, MeetingCooldown = 1.6f;
        private const float MeetingOverlap = MeetingDisplaySeconds - MeetingCooldown;
        private static float VoiceDelay(Voice mode) => mode switch
        {
            Voice.Call => 5, Voice.Whisper => 2, Voice.Talk or Voice.Aside => 2.5f,
            _ => throw new ArgumentOutOfRangeException(nameof(mode))
        };
        private bool MeetingsHeard => (channels & Channels.Meeting) != 0;
        private bool LocalHeard => (channels & Channels.Local) != 0;
        private bool PersonalHeard => (channels & Channels.Personal) != 0;
        private Earshot Book(Resident person)
        {
            if (!ears.TryGetValue(person, out var book)) ears.Add(person, book = new Earshot());
            return book;
        }

        private static Channels StudyChannels(bool authority, string loopback, string requested)
        {
            if (!authority || loopback != "1" || string.IsNullOrEmpty(requested)) return Channels.All;
            return requested switch
            {
                "meeting" => Channels.Meeting, "local" => Channels.Local,
                "both" => Channels.Together, "personal" => Channels.All,
                _ => throw new ArgumentException("Unknown Vigil channel study")
            };
        }

        private bool Listening(Resident p)
        {
            if (p == null || ResidentFallen(p) || !WatchRunning) return false;
            if (!net) return p == localResident || p == secondTraveller;
            int peer = NetPeerOf(p);
            return peer > 0 && Array.IndexOf(net.Peers, peer) >= 0;
        }

        private bool MayAddress(Resident p) => Listening(p) && !ResidentIsWolf(p) &&
            !IsBatFlying(p) && !NetMorphing(p) && (p != localResident || !ChangingShape) &&
            (net || p != secondTraveller || otherPose.morph == 0);

        private bool MaySpeakOutside(Voice mode)
        {
            if (!LocalHeard || CouncilActive || VigilAcoustics.Range(mode) <= 0 ||
                mode == Voice.Aside && !PersonalHeard || !MayAddress(localResident) ||
                (NetAuthority ? NetCrafting(netActingPeer) : CraftOpen)) return false;
            // A casualty can call for help even though they cannot move.
            if (IsIncapacitated(localResident)) return mode == Voice.Call;
            return ResidentCanAct(localResident);
        }

        private string VillageName(Resident person, int trade, int nth)
        {
            int peer = net ? NetPeerOf(person) : 0;
            string name = peer == 0 ? "" : net.GetName(peer);
            if (string.IsNullOrWhiteSpace(name))
            {
                var names = CouncilNames[trade];
                return nth < names.Length ? names[nth] : TradeNames[trade] + " " + (nth + 1);
            }
            // Admission also accepts glyphs the bitmap font cannot draw.
            // Preserve a pronounceable, unambiguous address in that case.
            if (!ValidSpeech(name, 36) || name.Contains('·')) return "Путник · " + peer;
            // A public accusation must still identify just one person when
            // two travellers give the same name at admission.
            foreach (var group in CouncilNames)
                foreach (var civilian in group)
                    if (civilian.Equals(name, StringComparison.OrdinalIgnoreCase)) return name + " · " + peer;
            foreach (var pair in netSeats)
                if (pair.Key != peer && net.GetName(pair.Key).Equals(name, StringComparison.OrdinalIgnoreCase))
                    return name + " · " + peer;
            return name;
        }

        private string VillageName(Resident person)
        {
            if (person == null) return "";
            int trade = CouncilTrade(person), nth = 0;
            foreach (var p in residents)
            {
                if (p == person) break;
                if (CouncilTrade(p) == trade) nth++;
            }
            return VillageName(person, trade, nth);
        }

        // Use the same alphabet as the lettering texture, including on the
        // dedicated server, without loading the texture or rich text markup.
        private static string speechAlphabet;
        private static bool ValidSpeech(string text, int limit)
        {
            if (string.IsNullOrWhiteSpace(text) || text.Length > limit) return false;
            speechAlphabet ??= JsonUtility.FromJson<HearthAlphabet>(
                Resources.Load<TextAsset>(HearthArt + "LetteringMetrics").text).alphabet;
            foreach (char c in text)
                if (c == '<' || c == '>' || speechAlphabet.IndexOf(c) < 0) return false;
            return true;
        }

        private bool CanDirect(Voice mode, Resident target)
        {
            if (target == null || target == localResident || !MayAddress(target)) return false;
            if (NetGuest && !netInSight.Contains(target)) return false;
            return Hearing.Hears(feet, target.at, mode);
        }

        private bool SpeakOutside(Voice mode, int to, string words)
        {
            if (!MaySpeakOutside(mode) || !ValidSpeech(words, LocalLetters)) return false;
            words = words.Trim();
            var speaker = localResident;
            var book = Book(speaker);
            float now = Time.timeSinceLevelLoad;
            if (now < book.ready || now < book.repeatAfter && string.Equals(book.last, words,
                    StringComparison.OrdinalIgnoreCase)) return false;
            var target = NetResident(to);
            if (to != 0 && !CanDirect(mode, target) || mode == Voice.Aside && target == null) return false;
            if (NetGuest)
            {
                SendSpeech(mode, to, words);
                return true;
            }
            string name = VillageName(speaker);
            book.ready = now + VoiceDelay(mode);
            book.last = words;
            book.repeatAfter = now + RepeatSeconds;
            book.Hear(watchDay, mode, speaker, target, name, words);
            foreach (var other in residents)
            {
                if (other == speaker || !Listening(other) || IsBatFlying(other)) continue;
                if (mode == Voice.Aside && target != other) continue;
                if (other != target && !Hearing.Hears(feet, other.at, mode)) continue;
                Book(other).Hear(watchDay, mode, speaker, target, name, words);
            }
            // The sender receives their own line even when completely alone.
            // There is no read receipt, list of bystanders or audience size.
            return true;
        }

        private void HearAtFire(CouncilSeat speaker, string words)
        {
            foreach (var seat in CouncilSeats)
                if (Listening(seat.person))
                    Book(seat.person).Hear(watchDay, Voice.Council, speaker.person, null, speaker.name, words);
        }

        // A sighting has no words and never originates in a client packet.
        // A beast seen without a witnessed change has no civilian handle.
        private void RememberSight(Resident observer, CouncilSight sight, Resident suspect)
        {
            if (!Listening(observer)) return;
            var mode = sight switch
            {
                CouncilSight.Rune => Voice.SeenRune, CouncilSight.Change => Voice.SeenChange,
                CouncilSight.Attack => Voice.SeenAttack, _ => Voice.UnknownBeast
            };
            Book(observer).Hear(watchDay, mode, suspect, null, VillageName(suspect), "");
        }

        // Only the resolved, in-range use of a mirror creates this receipt.
        // The other player does not learn which answer was returned.
        private void RememberReflection(Resident person)
        {
            if (person == null || net && !NetAuthority || !Listening(localResident)) return;
            bool veiled = ResidentIsWolf(person) || NetMorphing(person) ||
                          (IsWatchHunter(person) &&
                           Time.timeSinceLevelLoad - hunterTransform < hunterCivilian.Find("Transform").length) ||
                          (IsSecondTraveller(person) && otherPose.morph > 0);
            Voice mode = veiled ? Voice.MirrorVeiled :
                IsMarkedMonster(person) ? Voice.MirrorMarked : Voice.MirrorClear;
            Book(localResident).Hear(watchDay, mode, veiled ? null : person, null,
                                     veiled ? "" : VillageName(person), "");
        }

        private void SendSpeech(Voice mode, int target, string words)
        {
            NetSendCommand(NetSpeak, writer =>
            {
                writer.Write(watchDay);
                writer.Write((byte)councilPhase);
                writer.Write(MoonIsUp);
                writer.Write((byte)mode);
                writer.Write((ushort)target);
                writer.Write(words);
            });
        }

        private void ReceiveSpeech(BinaryReader reader)
        {
            if (reader.ReadInt32() != watchDay || reader.ReadByte() != (byte)councilPhase ||
                reader.ReadBoolean() != MoonIsUp) return;
            Voice mode = (Voice)reader.ReadByte();
            int target = reader.ReadUInt16();
            string words = reader.ReadString();
            if (reader.BaseStream.Position != reader.BaseStream.Length) return;
            if (mode == Voice.Council)
            {
                if (target == 0) CouncilSpeak(words);
            }
            else SpeakOutside(mode, target, words);
        }
    }
}
