#if UNITY_EDITOR
using System;
using System.IO;
using System.Text;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private void VerifySpeechProjection(RoomProjectionCheck room, FordVillage client)
        {
            for (int i = 3; i <= 8; ++i) room.Admit(i);
            NetStartWatch();
            var center = flatView.StartAt;
            Resident Person(int i) => netSeats[i];
            Earshot Ear(int i) => Book(Person(i));
            void PlaceAt(int i, float distance) => Person(i).at = center + distance * Vector2.right;
            int sequence = 0;
            void Say(int who, Voice mode, string words, int target = 0, int epoch = 0, int day = 0,
                     int phase = 0, bool replay = false, bool trailing = false, bool reversed = false)
            {
                using var stream = new MemoryStream();
                using var w = new BinaryWriter(stream);
                w.Write(NetSpeak);
                w.Write(netRound + epoch);
                w.Write(replay ? sequence : ++sequence);
                w.Write(watchDay + day);
                w.Write((byte)((int)councilPhase + phase));
                w.Write(reversed ? !MoonIsUp : MoonIsUp);
                w.Write((byte)mode);
                w.Write((ushort)target);
                w.Write(words);
                if (trailing) w.Write((byte)7);
                var data = stream.ToArray();
                NetReceiveCommand(who, data, data.Length);
            }
            bool Contains(int peer, string words)
            {
                room.Project(peer);
                return Encoding.UTF8.GetString(netBuffer.GetBuffer(), 0, (int)netBuffer.Length).Contains(words);
            }
            bool Got(int peer, string words) => Ear(peer).lines.Exists(row => row.words == words);
            void Ready(int who) => Ear(who).ready = 0;
            int To(int who) => NetResidentId(Person(who));

            room.Check(StudyChannels(false, "1", "local") == Channels.All &&
                       StudyChannels(true, "0", "meeting") == Channels.All &&
                       StudyChannels(true, "1", "both") == Channels.Together &&
                       StudyChannels(true, "1", "personal") == Channels.All,
                       "Only an explicitly loopback-bound authority can restrict channels");
            int[] x = { 0, 12, 18, 56, 126, 154, 251, 280 };
            for (int i = 1; i <= 8; ++i) PlaceAt(i, x[i - 1]);
            var terrain = Hearing;
            // Isolate channel semantics after the real map comparison.
            var bounds = new Rect(0, 0, map.width, map.height);
            acoustics = new VigilAcoustics(bounds, Array.Empty<Rect>(), Array.Empty<VigilAcoustics.Screen>());
            Say(1, Voice.Whisper, "Мак у моста", To(2));
            room.Check(Got(1, "Мак у моста") && Got(2, "Мак у моста") && Got(3, "Мак у моста") &&
                       !Got(4, "Мак у моста") && Ear(3).lines[0].target == Person(2),
                       "An addressed whisper can be overheard by a nearby third participant");
            PlaceAt(3, 999);
            PlaceAt(4, 1);
            room.Check(!Contains(4, "Мак у моста") && Contains(3, "Мак у моста") &&
                       client.Book(client.localResident).lines[0].words == "Мак у моста",
                       "Moving after acceptance cannot acquire or erase a private delivery");
            room.Check(!Contains(3, "Мак у моста") && client.Book(client.localResident).serial == 1,
                       "Delta sent once even when the reliable world state repeats");
            PlaceAt(3, 18);
            PlaceAt(4, 56);
            Say(1, Voice.Call, "Не прошло");
            Ready(1);
            Say(1, Voice.Talk, "мак У МОСТА");
            Say(1, Voice.Talk, "   ");
            Say(1, Voice.Talk, "Контроль\n");
            Say(1, Voice.Talk, "Вид\u202E");
            Say(1, Voice.Talk, "<метка>");
            Say(1, Voice.Talk, new string('Я', LocalLetters + 1));
            Say(1, Voice.Talk, "Лишнее", trailing: true);
            Say(1, Voice.Talk, "Иной день", day: -1);
            Say(1, Voice.Talk, "Иная фаза", phase: 1);
            Say(1, Voice.Talk, "Иная ночь", reversed: true);
            Say(1, Voice.Talk, "Старый пакет", replay: true);
            Say(1, Voice.Talk, "Иной дозор", epoch: -1);
            Say(1, Voice.SeenChange, "Подложное свидетельство");
            Say(1, Voice.Council, "Ложный сход");
            Say(1, Voice.Aside, "Нет адресата");
            Say(1, Voice.Aside, "Самому себе", To(1));
            Say(1, Voice.Aside, "Слишком далеко", To(4));
            Say(1, Voice.Aside, "Чужая цель", 65535);
            room.Check(Ear(1).serial == 1 && Ear(1).ready == 0,
                       "Cooldown, repetition, malformed, stale, spoofed and distant commands produce no line" +
                       (Ear(1).serial == 1 ? "" : " unexpected test line " + Ear(1).last));
            Say(1, Voice.Aside, "Бирюза", To(2));
            room.Check(Contains(2, "Бирюза") && !Contains(3, "Бирюза") && Ear(3).serial == 1 &&
                       !Got(4, "Бирюза"), "Personal line excludes a close eavesdropper even at packet level");
            Ready(1);
            Say(1, Voice.Talk, "Снова у мельницы");
            room.Check(Got(3, "Снова у мельницы") && Ear(3).serial == 2 && Got(5,"Снова у мельницы") &&
                       !Got(6,"Снова у мельницы"), "No private gaps and no spill outside normal range");
            Ready(1);
            Owner(Person(1)).wounded = true;
            Say(1, Voice.Talk, "Не в силах");
            Say(1, Voice.Call, "Помогите у воды");
            room.Check(!Got(1, "Не в силах") && Got(7, "Помогите у воды") && !Got(8, "Помогите у воды"),
                       "Only a call can leave an incapacitated seat and it has a finite reach");
            Owner(Person(1)).wounded = false;
            Ready(1);
            var pose = netPoses[Person(1)];
            pose.wolf = true;
            pose.morph = 1;
            netPoses[Person(1)] = pose;
            Say(1, Voice.Talk, "Раскрытие");
            Say(2, Voice.Aside, "Деанонимизация", To(1));
            Say(2, Voice.Talk, "Уходи");
            room.Check(!Got(1, "Раскрытие") && !Got(1, "Деанонимизация") && Got(1, "Уходи"),
                       "Changed form can overhear but cannot speak or be addressed by civilian identity");
            pose.wolf = false;
            pose.morph = 0;
            netPoses[Person(1)] = pose;
            acoustics = new VigilAcoustics(bounds,
                new[] { new Rect(center.x + 6, 0, .1f, map.height) }, Array.Empty<VigilAcoustics.Screen>());
            Say(1, Voice.Aside, "Стена", To(2));
            Say(1, Voice.Call, "За стеной");
            room.Check(!Got(1,"Стена") && Got(1,"За стеной") && !Contains(2,"За стеной"),
                       "The actual command path rejects a private wall crossing and suppresses a blocked call");
            acoustics = terrain;
            VerifySpeechCrowd(room, client);
        }

        private void VerifySpeechCrowd(RoomProjectionCheck room, FordVillage client)
        {
            Resident Person(int i) => netSeats[i];
            Earshot Ear(int i) => Book(Person(i));
            var origin = flatView.StartAt;
            void Set(int i, float x) => Person(i).at = origin + new Vector2(x, 0);
            for (int i = 1; i <= 8; ++i) Set(i, i * 1.5f);
            ears.Clear();
            client.ears.Clear();
            for (int i = 1; i <= 8; ++i)
            {
                bool accepted = false;
                WithNetPeer(i, () => accepted = SpeakOutside(Voice.Talk, 0, "Лист " + i));
                if (!accepted) throw new InvalidDataException("Missing simultaneous speaker " + i);
            }
            bool all = true;
            for (int i = 1; i <= 8; ++i)
            {
                room.Project(i);
                all &= Ear(i).serial == 8 && Ear(i).lines[7].speaker == Person(8) &&
                       client.Book(client.localResident).serial == 8 && netBuffer.Length < 32768;
            }
            room.Check(all, "Eight simultaneous speakers each receive eight ordered lines in bounded packets");
            room.Project(1);
            room.AsControlledGuest(() => client.VerifyVoiceInterface(room));
            var longRun = new Earshot();
            for (int i = 0; i < 500; ++i)
                longRun.Hear(1, Voice.Talk, Person(1), null, "Марта", "Строка");
            room.Check(longRun.lines.Count == Earshot.Limit && longRun.lines[0].number == 477,
                       "A sustained conversation retains a bounded personal tail with detectable eviction");

            VerifyConversationTraffic(room, client);
            ears.Clear();
            client.ears.Clear();
            Set(5, 500);
            WithNetPeer(1, () => RememberCouncilWitness(Person(1), CouncilSight.Attack));
            room.Check(Ear(2).lines.Count == 1 && Ear(2).lines[0].mode == Voice.UnknownBeast &&
                       Ear(2).lines[0].speaker == null && Ear(2).lines[0].name == "" && Ear(5).serial == 0,
                       "An observed attack by itself never reveals a civilian identity");
            WithNetPeer(1, () => RememberCouncilWitness(Person(1), CouncilSight.Change));
            room.Check(Ear(2).lines[1].speaker == Person(1) && Ear(5).serial == 0 && Ear(1).serial == 0,
                       "Only actual close witnesses can link a seen change to a person");
            room.DropWorker(1);
            WithNetPeer(2, () => SpeakOutside(Voice.Talk, 0, "Пока тебя нет"));
            room.ResumeWorker();
            room.Project(1);
            room.Check(Ear(1).serial == 0 && !Encoding.UTF8.GetString(netBuffer.ToArray()).Contains("Пока тебя нет"),
                       "A resumed lease has no missed conversation replay");

            bool Local(Voice mode, string words, int id = 0)
            {
                bool accepted = false;
                WithNetPeer(1, () => accepted = SpeakOutside(mode, id, words));
                return accepted;
            }
            channels = Channels.Meeting;
            room.Check(!Local(Voice.Talk, "Тишина"), "Meeting-only study blocks local words at authority");
            channels = Channels.Together;
            room.Check(!Local(Voice.Aside, "Тайна", NetResidentId(Person(2))) && Local(Voice.Whisper, "Шёпот"),
                       "Combined study enables whispers but blocks a personal aside");
            channels = Channels.All;
            Owner(Person(8)).lost = true;
            Person(2).at = CouncilBellDoor;
            timeOfDay = .66f;
            WithNetPeer(2, () => room.Check(TryRingCouncil(), "The ordinary bell still starts a meeting"));
            StepCouncil(RingSeconds + .01f);
            bool SpeakAtMeeting()
            {
                bool accepted = false;
                WithNetPeer(2, () => accepted = CouncilSpeak("Общий костёр"));
                return accepted;
            }
            channels = Channels.Local;
            room.Check(!SpeakAtMeeting() && !Local(Voice.Talk, "Поздний разговор"),
                       "The silent meeting retains phases and blocks both speech commands");
            channels = Channels.All;
            room.Check(SpeakAtMeeting(), "A participant can speak in discussion");
            room.Project(8);
            room.Check(!Encoding.UTF8.GetString(netBuffer.ToArray()).Contains("Общий костёр") &&
                       client.Book(client.localResident).lines.Count == 0 &&
                       !client.CouncilSeats.Exists(s => !string.IsNullOrEmpty(s.spoken)),
                       "A fallen spectator gets no meeting line or personal event in its packet");
            room.AsControlledGuest(() => room.Check(client.VigilWatch().Earshot == null &&
                !client.VigilWatch().Available.Contains(Actor.Protocol.Vigil.V1.ActionKind.Say),
                "A spectator has no speech command or personal feed on the Actor bridge"));
            room.Project(5);
            room.Check(Encoding.UTF8.GetString(netBuffer.ToArray()).Contains("Общий костёр") &&
                       client.CouncilSeats.Exists(s => s.spoken == "Общий костёр"),
                       "A remote participant hears the fire and sees the existing meeting bubble");
            room.AsControlledGuest(() =>
            {
                var opened = client.VigilWatch();
                room.Check(opened.PhaseDurationSeconds == 120 && opened.PhaseSecondsLeft == 120,
                           "A remote player starts with two full minutes for discussion");
                var receipt = opened.Earshot;
                room.Check(receipt.Recent.Count == 1 && receipt.Recent[0].Kind == "council" &&
                           receipt.Recent[0].Person == NetResidentId(Person(2)) &&
                           receipt.Self == NetResidentId(Person(5)) && receipt.Available.Count == 0,
                           "The bridge distinguishes one personally heard meeting line from local affordances");
            });
            using (var legacy = new BinaryReader(new MemoryStream(Array.Empty<byte>())))
                room.Check(ReadDiscussionLength(legacy) == 23, "A legacy snapshot keeps the former discussion clock");
            StepCouncil(115f);
            WithNetPeer(3, () => room.Check(CouncilSpeak("Скажите, кто видел?"),
                       "A different player may still speak after 115 seconds"));
            room.Project(5);
            room.AsControlledGuest(() =>
            {
                var late = client.VigilWatch();
                room.Check(late.Stamp.Phase == "discussion" && late.PhaseSecondsLeft == 5 &&
                           late.PhaseDurationSeconds == 120 &&
                           client.CouncilSeats.Exists(s => s.spoken == "Скажите, кто видел?"),
                           "A guest receives a late message with five seconds still on the clock");
            });
            StepCouncil(CouncilRemaining + .1f);
            room.Check(councilPhase == CouncilPhase.Voting && !SpeakAtMeeting() && !Local(Voice.Call, "Поздно"),
                       "Voting still starts on time and closes both composition paths");
            room.Project(5);
            room.AsControlledGuest(() => room.Check(client.VigilWatch().PhaseDurationSeconds == 18 &&
                client.VigilWatch().PhaseSecondsLeft == 18, "The ballot still gets up to eighteen seconds"));
            vigil = Vigil.VillageWins;
            NetStartWatch();
            room.Project(1);
            room.Check(Ear(1).serial == 0 && client.Book(client.localResident).lines.Count == 0 &&
                       !Encoding.UTF8.GetString(netBuffer.ToArray()).Contains("Общий костёр"),
                       "A rematch clears voice history, witnesses and timers");
            VerifyMirrorProjection(room, client);
        }

        private void VerifyMirrorProjection(RoomProjectionCheck room, FordVillage client)
        {
            int marked = NetPeerOf(rivalTraveller);
            int viewer = marked == 1 ? 2 : 1;
            int other = 1;
            while (other == viewer || other == marked) ++other;
            var observer = netSeats[viewer];
            var target = netSeats[marked];
            var witness = netSeats[other];
            var bag = Owner(observer).bag;
            observer.at = flatView.StartAt;
            target.at = observer.at + Vector2.right * 8;
            witness.at = observer.at + Vector2.right * 12;
            void Check(Resident person)
            {
                using var input = new BinaryReader(new MemoryStream(BitConverter.GetBytes((ushort)NetResidentId(person))));
                WithNetPeer(viewer, () => NetAction(viewer, NetUse, input));
            }
            WithNetPeer(viewer, () => room.Check(!SpeakOutside(Voice.MirrorMarked, NetResidentId(target), "Нет"),
                "A voice packet cannot forge a mirror result"));
            Check(target);
            bag.RestorePocket(0, FordItem.MirrorCharm, 2);
            bag.RestoreSelection(0);
            target.at += Vector2.right * 300;
            Check(target);
            room.Check(Book(observer).serial == 0 && bag.Total(FordItem.MirrorCharm) == 2,
                       "Missing or out-of-reach mirrors give no private information");
            target.at = observer.at + Vector2.right * 8;
            Check(witness);
            Check(target);
            room.Check(bag.Total(FordItem.MirrorCharm) == 0 && Book(observer).serial == 2 &&
                       Book(target).serial == 0 && Book(witness).serial == 0,
                       "Only the actual holder receives mirror evidence for two resolved targets");
            room.Project(viewer);
            room.AsControlledGuest(() =>
            {
                var seen = client.VigilWatch().Earshot.Recent;
                room.Check(seen.Count == 2 && seen[0].Kind == "sight_clear" && seen[0].Person == NetResidentId(witness)
                           && seen[1].Kind == "sight_marked" && seen[1].Person == NetResidentId(target)
                           && seen[0].Words == "" && seen[1].Words == "",
                           "Mirror findings retain their actual targets through the wire and Actor projection");
            });
            room.Project(other);
            room.AsControlledGuest(() => room.Check(client.VigilWatch().Earshot.Recent.Count == 0,
                "The nearby checked player receives no trace of the reflection"));
            bag.RestorePocket(0, FordItem.MirrorCharm, 2);
            bag.RestoreSelection(0);
            var pose = netPoses[target];
            pose.wolf = true;
            pose.morph = .4f;
            netPoses[target] = pose;
            Check(target);
            pose.morph = 1;
            netPoses[target] = pose;
            Check(target);
            room.Project(viewer);
            room.AsControlledGuest(() =>
            {
                var seen = client.VigilWatch().Earshot.Recent;
                room.Check(seen.Count >= 2 && seen[seen.Count - 2].Kind == "sight_veiled" &&
                           seen[seen.Count - 1].Kind == "sight_veiled" &&
                           seen[seen.Count - 2].Person == 0 && seen[seen.Count - 1].Person == 0 &&
                           seen[seen.Count - 2].Name == "" && seen[seen.Count - 1].Name == "",
                           "Neither transformation nor a beast reflection reveals a civilian handle");
            });
            pose.wolf = false;
            pose.morph = .6f;
            netPoses[target] = pose;
            room.DropWorker(marked);
            NetExpire(marked);
            bag.RestorePocket(0, FordItem.MirrorCharm, 2);
            bag.RestoreSelection(0);
            Check(target);
            hunterTransform -= 5;
            Check(target);
            room.Project(viewer);
            room.AsControlledGuest(() =>
            {
                var seen = client.VigilWatch().Earshot.Recent;
                room.Check(seen.Count >= 2 && seen[seen.Count - 2].Kind == "sight_veiled" &&
                           seen[seen.Count - 2].Person == 0 && seen[seen.Count - 2].Name == "" &&
                           seen[seen.Count - 1].Kind == "sight_marked" &&
                           seen[seen.Count - 1].Person == NetResidentId(target),
                           "A departing hunter stays anonymous through the return to human form");
            });
        }
    }
}
#endif
