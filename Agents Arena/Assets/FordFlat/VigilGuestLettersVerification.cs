#if UNITY_EDITOR
using System.Linq;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Two Play Mode scenes without sockets. Carry the guest's own command
        // buffer across, then project the authority's normal recipient delta.
        private void VerifyGuestLetters(RoomProjectionCheck room, FordVillage client)
        {
            NetStartWatch();
            var author = netSeats[1];
            var neighbour = netSeats[2];
            author.at = neighbour.at = flatView.StartAt;
            client.netWriter = new StateWriter(client.netBuffer);
            var keys = InputSystem.AddDevice<Keyboard>();
            const string field = "Кто что видел?";
            const string reply = "Я не зверь. С чего вы взяли?";

            void Receive()
            {
                room.Project(1);
                room.AsControlledGuest(() => client.UpdateCouncilHudInput(keys, null, 640, 360, 1));
            }

            void Press(params Key[] chord)
            {
                room.AsControlledGuest(() =>
                {
                    InputSystem.QueueStateEvent(keys, new KeyboardState(chord));
                    InputSystem.Update();
                    if (!client.UpdateVoiceInput(keys, null, 640, 360, 1))
                        client.UpdateCouncilHudInput(keys, null, 640, 360, 1);
                    InputSystem.QueueStateEvent(keys, new KeyboardState());
                    InputSystem.Update();
                });
            }

            void Write(string words)
            {
                room.AsControlledGuest(() =>
                {
                    foreach (char c in words) InputSystem.QueueTextEvent(keys, c);
                    InputSystem.Update();
                });
            }

            void Deliver(byte opcode, int expected)
            {
                var packet = client.netBuffer.ToArray();
                room.Check(client.netLocalSequence == expected && packet.Length >= 9 && packet[0] == opcode,
                    "The keyboard guest emitted command " + expected + " exactly once");
                NetReceiveCommand(1, packet, packet.Length);
            }

            try
            {
                Receive();
                Press(Key.LeftShift, Key.Enter);
                Write(field);
                Receive();
                room.Check(client.voicePage && client.voiceText == field && client.netLocalSequence == 0,
                    "A map draft survives the next network snapshot without reaching another guest");
                Press(Key.Enter);
                Deliver(NetSpeak, 1);
                room.Check(Book(neighbour).lines.Count(row => row.words == field && row.speaker == author &&
                           row.mode == Voice.Talk) == 1, "A neighbour receives the typed map question once");
                Receive();
                room.Check(!client.voicePage && client.Book(client.localResident).lines.Exists(row =>
                           row.words == field && row.speaker == client.localResident),
                           "The author sees the authority's personal echo of the question");

                timeOfDay = .66f;
                author.at = CouncilBellDoor;
                WithNetPeer(1, () => room.Check(TryRingCouncil(), "The speaker can call the council"));
                StepCouncil(RingSeconds + .1f);
                Receive();
                string words = "Думаю, что " + SeatFor(neighbour).name + " — волк.";
                Press(Key.Enter);
                Write(words);
                StepCouncil(TalkSeconds - 5);
                Receive();
                Press(Key.PageUp);
                Receive();
                room.Check(client.councilJournal && client.councilDraft == words &&
                           client.netLocalSequence == 1 && Mathf.Abs(client.CouncilRemaining - 5) < .1f,
                           "The late Cyrillic draft survives a network update and a journal read");
                Press(Key.Enter);
                room.Check(!client.councilJournal && client.councilDraft == words && client.netLocalSequence == 1,
                           "Returning to the draft sends no accusation");
                Press(Key.Enter);
                Deliver(NetSpeak, 2);
                room.Check(Book(neighbour).lines.Count(row => row.words == words && row.speaker == author &&
                           row.mode == Voice.Council) == 1 && SeatFor(author).ballot == Uncast,
                           "The named guest receives the typed accusation without an implied ballot");
                WithNetPeer(2, () => room.Check(CouncilSpeak(reply), "The other guest can answer before voting"));
                Receive();
                room.Check(client.CouncilLocalSeat.spoken == words &&
                           client.Book(client.localResident).lines.Count(r => r.words == reply &&
                           r.speaker != client.localResident && r.mode == Voice.Council) == 1,
                           "The personal echo and the other guest's answer reach the author separately");

                StepCouncil(5.1f);
                Receive();
                int choice = SeatFor(neighbour).number - 1;
                Press((Key)((int)Key.Digit1 + choice));
                Receive();
                Press(Key.PageUp);
                Receive();
                Press(Key.Enter);
                room.Check(!client.councilJournal && client.councilChoice == choice &&
                           client.netLocalSequence == 2 && SeatFor(author).ballot == Uncast,
                           "Closing the ballot journal preserves a tentative vote across updates");
                Press(Key.Enter);
                Deliver(NetVote, 3);
                Receive();
                Press(Key.Digit0);
                Press(Key.Enter);
                room.AsControlledGuest(() =>
                {
                    var view = client.VigilCouncil();
                    room.Check(SeatFor(author).ballot == choice && view.Voted && view.OwnChoice == choice + 1 &&
                               client.netLocalSequence == 3,
                               "The server returns one named ballot and the author cannot replace it");
                });
                room.Project(2);
                room.AsControlledGuest(() =>
                {
                    var view = client.VigilCouncil();
                    room.Check(!view.Voted && view.OwnChoice == 0 && view.Seats.All(s => s.Votes == 0),
                               "The named guest learns neither a vote target nor an early tally");
                });
            }
            finally
            {
                client.CloseVoicePage();
                client.CloseCouncilDraft();
                InputSystem.RemoveDevice(keys);
            }
        }
    }
}
#endif
