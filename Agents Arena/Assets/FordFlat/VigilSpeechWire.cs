using System.IO;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Written at the tail of the existing reliable, sequenced recipient
        // snapshot. No broadcast packet or guest-side distance filter.
        private void NetWriteSpeech(BinaryWriter w, Resident recipient, float now)
        {
            w.Write((byte)channels);
            var book = Book(recipient);
            bool live = Listening(recipient);
            w.Write(live ? NetLeft(book.ready, now) : 0f);
            int count = live ? Mathf.Min(book.lines.Count, book.serial - book.written) : 0;
            w.Write((byte)count);
            for (int i = book.lines.Count - count; i < book.lines.Count; ++i)
            {
                var row = book.lines[i];
                w.Write(row.number);
                w.Write((byte)row.day);
                w.Write(now - row.at);
                w.Write((byte)row.mode);
                w.Write((byte)NetResidentId(row.speaker));
                w.Write((byte)NetResidentId(row.target));
                w.Write(row.name);
                w.Write(row.words);
            }
            book.written = book.serial;
        }

        private void NetReadSpeech(BinaryReader r, float now)
        {
            channels = (Channels)r.ReadByte();
            var book = Book(localResident);
            book.ready = now + r.ReadSingle();
            int count = r.ReadByte();
            for (int i = 0; i < count; ++i)
            {
                int number = r.ReadInt32(), day = r.ReadByte();
                float at = now - r.ReadSingle();
                var mode = (Voice)r.ReadByte();
                var person = NetResident(r.ReadByte());
                var target = NetResident(r.ReadByte());
                string name = r.ReadString(), words = r.ReadString();
                if (number <= book.serial || ResidentFallen(localResident) || !WatchRunning) continue;
                book.Add(new Heard(number, day, at, mode, person, target, name, words));
                if (person == localResident && mode < Voice.Council)
                {
                    book.last = words;
                    book.repeatAfter = at + RepeatSeconds;
                }
            }
            if (ResidentFallen(localResident) || !WatchRunning)
            {
                book.lines.Clear();
                return;
            }
            // Reconstruct the existing bubble and vote tooltip from personally
            // received lines. A disconnected seat cannot replay missed speech.
            if (!MeetingsHeard || !CouncilActive || CouncilLocalSeat == null) return;
            foreach (var row in book.lines)
            {
                if (row.mode != Voice.Council || row.day != councilLastDay) continue;
                var seat = SeatFor(row.speaker);
                if (seat == null) continue;
                seat.spoken = row.words;
                seat.speechUntil = row.at + MeetingDisplaySeconds;
            }
        }
    }
}
