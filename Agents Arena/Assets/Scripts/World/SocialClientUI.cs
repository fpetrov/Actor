using System;
using System.Collections.Generic;
using System.Linq;
using Actor.Networking;
using Actor.Presentation;
using Actor.UI;
using AgentsArena.ActorProtocol.V1;
using Google.Protobuf;
using UnityEngine;
#if !UNITY_SERVER
using UnityEngine.InputSystem;
using UnityEngine.UIElements;
#endif

namespace Actor.World
{
    // Retained presenter over the local owner's targeted observation endpoint.
    public sealed class SocialClientUI : MonoBehaviour
    {
#if !UNITY_SERVER
        private NetworkSocialMatch owner;
        private NetworkCooperation communication;
        private VisualElement hud, toolbar, actionSheet, actionList, meeting, meetingRoster, meetingMain, ballot, candidateGrid, result, death, waiting, work;
        private Label title, assignment, progress, countdown, cooldown, meetingTitle, meetingTime, voteStatus, workTime;
        private Label inactiveHeading, inactiveBody;
        private Button actionsButton, ready, messages, confirm, skip, meetingMessages;
        private CommunicationPanel chat;
        private VisualElement chatSheet;
        private ScrollView rosterScroll;
        private VisualElement taskTrack, taskFill;
        private AtmosphericArtCatalog crewArt;
        private SocialWaitingPlayersObservation renderedWaiting;
        private SocialMeetingObservation renderedMeeting;
        private readonly Dictionary<string, (Button button, Label mark)> ballotChoices = new();
        private string renderedSelection;
        private bool renderedCanVote;
        private SocialOwnTaskWorkObservation renderedWork;
        private bool renderedSettled;
        private TaskInstrument instrument;
        private string actionSignature = "", summarySignature = "", selection, shownMeeting = "";
        private string feedbackSignature = "";
        private bool detailsOpen, chatOpen, votePending, meetingChat;
        private SocialPhase shownPhase;
        private SocialLife shownLife;
        private long Now => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        private void Awake() { owner = GetComponent<NetworkSocialMatch>(); communication = GetComponent<NetworkCooperation>(); }
        private void Build()
        {
            if (ArenaUI.HudLayer == null) return;
            crewArt = AtmosphericArtCatalog.Load();
            renderedWork = null; instrument = null; workTime = null;
            renderedWaiting = null; renderedMeeting = null;
            actionSignature = summarySignature = "";
            hud = ArenaUI.Panel("", "hud social-hud", ArenaUI.HudLayer);
            hud.Clear(); // The compact card has its own two rows, not an empty panel heading.
            var identityRow = ArenaUI.Element("social-hud-row", hud);
            title = ArenaUI.Text("", "social-hud-phase", identityRow);
            assignment = ArenaUI.Text("", "social-hud-assignment", identityRow);
            var metricsRow = ArenaUI.Element("social-hud-row", hud);
            progress = ArenaUI.Text("", "social-hud-metric", metricsRow);
            countdown = ArenaUI.Text("", "social-hud-metric social-hud-clock", metricsRow);
            cooldown = ArenaUI.Text("", "social-hud-metric social-hud-cooldown", metricsRow);
            taskTrack = ArenaUI.Element("shift-progress", hud);
            taskFill = ArenaUI.Element("shift-progress-fill", taskTrack);
            toolbar = ArenaUI.Element("hud-actions", ArenaUI.HudLayer);
            ready = ArenaUI.Button("Ready", () => owner.Submit(new SocialReadyCommand { Context = owner.Context(), Ready = !owner.Own.Ready }), "primary", toolbar);
            actionsButton = ArenaUI.Button("E · Actions", () => { detailsOpen = !detailsOpen; chatOpen = false; }, "", toolbar);
            messages = ArenaUI.Button("T · Chat", () => { chatOpen = !chatOpen; detailsOpen = false; }, "", toolbar);
            ArenaUI.Button("Rules", ShowRules, "quiet", toolbar);
            actionSheet = ArenaUI.Panel("Tasks & nearby actions", "action-sheet", ArenaUI.ScreenLayer);
            work = ArenaUI.Element("participant", actionSheet);
            work.style.flexShrink = 0; // Current work choices remain above the scrolling task list.
            var scroll = new ScrollView(); scroll.style.flexGrow = 1; scroll.style.minHeight = 0;
            actionSheet.Add(scroll); actionList = scroll.contentContainer;
            chatSheet = ArenaUI.Panel("Communications", "action-sheet", ArenaUI.ScreenLayer);

            chat = new CommunicationPanel(communication, chatSheet, true);
            meeting = ArenaUI.Element("panel full-screen meeting-screen", ArenaUI.ScreenLayer);
            var heading = ArenaUI.Element("row spaced", meeting);
            meetingTitle = ArenaUI.Text("", "heading grow", heading); meetingTime = ArenaUI.Text("", "eyebrow", heading);
            meetingMessages = ArenaUI.Button("Messages", () => meetingChat = !meetingChat, "quiet", heading);

            var columns = ArenaUI.Element("meeting-columns", meeting);
            // Six rows fit at the default 800x600 scale. Keep a real scroll
            // viewport for larger accessibility scales and smaller windows.
            rosterScroll = new ScrollView(ScrollViewMode.Vertical);
            rosterScroll.AddToClassList("meeting-roster");
            columns.Add(rosterScroll);
            meetingRoster = rosterScroll.contentContainer;
            meetingMain = ArenaUI.Element("meeting-main", columns);
            ballot = ArenaUI.Element("grow", meetingMain);
            var candidates = new ScrollView(); candidates.style.flexGrow = 1; ballot.Add(candidates);
            candidateGrid = ArenaUI.Element("candidate-grid", candidates);
            var footer = ArenaUI.Element("ballot-footer row", ballot);
            voteStatus = ArenaUI.Text("Select a participant or Skip.", "muted grow", footer);
            skip = ArenaUI.Button("Skip", () => selection = "", "quiet gap", footer);
            confirm = ArenaUI.Button("Confirm ballot", ConfirmVote, "primary", footer);
            result = ArenaUI.Panel("Expedition complete", "full-screen debrief", ArenaUI.ScreenLayer);
            death = ArenaUI.Panel("", "death", ArenaUI.ScreenLayer);
            inactiveHeading = death.Q<Label>();
            inactiveBody = ArenaUI.Text("", "body", death);
            ArenaUI.Button("Return to rooms", Leave, "quiet", death);
            waiting = ArenaUI.Element("social-hud-roster", hud);
            owner.PermittedEvent += OnEvent;
            ArenaUI.EscapeRequested += Escape;
        }
        private void Update()
        {
            bool active = owner != null && owner.IsSpawned && owner.IsOwner && owner.IsClient && SocialVisibilitySystem.IsSocial(owner.NetworkManager) && owner.HasOwnState;
            if (!active) { SetVisible(false); return; }
            if (hud == null) Build(); if (hud == null) return;
            var vm = new SocialViewModel(owner, Now);
            if (shownLife != owner.Own.Life)
            {
                shownLife = owner.Own.Life;
                if (!vm.Alive) { ArenaUI.CloseModal(); detailsOpen = chatOpen = false; }
            }
            if (shownPhase != vm.Phase)
            {
                shownPhase = vm.Phase; actionSignature = ""; renderedMeeting = null; meetingChat = vm.Phase == SocialPhase.Discussion;
                if (vm.Meeting || vm.Terminal || !vm.Alive) { chatOpen = detailsOpen = false; ArenaUI.CloseModal(); }
                SettleIn(vm.Terminal ? result : vm.Meeting ? meeting : hud);
            }
            if (shownMeeting != owner.Meeting.MeetingId)
            { shownMeeting = owner.Meeting.MeetingId; selection = null; votePending = false; renderedMeeting = null; }
            bool boarding = vm.Phase == SocialPhase.WaitingForPlayers;
            bool spectator = owner.Own.Life == SocialLife.Spectator;
            title.text = boarding ? "Boarding" : spectator ? "Observing" : vm.Phase == SocialPhase.Exploration ? "Explore" : "Preparing";
            ArenaUI.Show(assignment, !boarding && !spectator);
            ArenaUI.Show(actionsButton, vm.Phase == SocialPhase.Exploration);
            title.tooltip = vm.Heading; assignment.text = vm.Assignment; assignment.tooltip = vm.Assignment;
            progress.text = boarding ? SeatRange() + " crew" : "Tasks " + owner.State.CrewTasksCompleted + "/" + owner.State.TaskThreshold;
            ArenaUI.Show(taskTrack, vm.Phase == SocialPhase.Exploration && owner.State.TaskThreshold > 0);
            if (owner.State.TaskThreshold > 0)
                taskFill.style.width = Length.Percent(100 * Mathf.Clamp01((float)owner.State.CrewTasksCompleted / owner.State.TaskThreshold));
            countdown.text = boarding ? owner.Waiting.ReadyCount + "/" + owner.Waiting.Players.Count + " ready" : vm.Countdown;
            bool showCooldown = owner.Emergency.Active || owner.Own.Alignment == SocialAlignment.Impostor && vm.Human;
            cooldown.text = owner.Emergency.Active ? "LIFE SUPPORT · " + SocialViewModel.Seconds(owner.Emergency.EndsAtUnixMs, Now) + "s" : vm.Cooldown;
            cooldown.tooltip = cooldown.text; ArenaUI.Show(cooldown, showCooldown);
            if (feedbackSignature != owner.LastAction)
            {
                feedbackSignature = owner.LastAction;
                if (vm.Human && !string.IsNullOrEmpty(feedbackSignature)) ArenaUI.Toast(Feedback(feedbackSignature));
            }
            ArenaUI.Show(hud, !vm.Meeting && !vm.Terminal);
            ArenaUI.Show(toolbar, !vm.Meeting && !vm.Terminal && vm.Alive && vm.Human);
            ArenaUI.Show(ready, vm.Phase == SocialPhase.WaitingForPlayers);
            ready.text = owner.Own.Ready ? "✓ Ready" : "Ready";
            ready.tooltip = owner.Own.Ready ? "Undo readiness" : "Confirm that you are ready to begin";
            ArenaUI.Show(actionSheet, detailsOpen && vm.Human && vm.Alive && vm.Phase == SocialPhase.Exploration);
            ArenaUI.Show(chatSheet, chatOpen && vm.Human && vm.Alive && !vm.Meeting && !vm.Terminal);
            ArenaUI.Show(meeting, vm.Meeting); ArenaUI.Show(result, vm.Terminal);
            bool inactive = !vm.Alive && !vm.Meeting && !vm.Terminal && owner.Own.Life != SocialLife.Unspecified;
            ArenaUI.Show(death, inactive);
            if (inactive)
            {
                inactiveHeading.text = spectator ? "Expedition in progress" : "You are out of play";
                inactiveBody.text = spectator ? "The crew has already departed. Stay for the result or join another room."
                    : "Your shift has ended. You can stay for the crew’s debrief.";
            }
            messages.text = "T · Chat" + (chat.Unread > 0 ? " (" + chat.Unread + ")" : "");
            chat.Tick(vm.Meeting && meetingChat || chatOpen, vm.Human && vm.Alive);
            if (vm.Meeting)
            {
                if (chat.Root.parent != meetingMain) meetingMain.Add(chat.Root);
                meetingTitle.text = vm.Heading; meetingTime.text = vm.Countdown;
                ArenaUI.Show(meetingMessages, vm.Phase == SocialPhase.Voting);
                meetingMessages.text = meetingChat ? "Back to ballot" : "Messages" + (chat.Unread > 0 ? " (" + chat.Unread + ")" : "");
                ArenaUI.Show(rosterScroll, meetingChat);
                ArenaUI.Show(chat.Root, meetingChat);
                RenderMeeting(vm);
            }
            else { if (chat.Root.parent != chatSheet) chatSheet.Add(chat.Root); ArenaUI.Show(chat.Root, true); }
            if (vm.Terminal) RenderSummary();
            if (detailsOpen && vm.Alive) { RenderActions(); RenderWork(); }
            if (boarding) RenderWaiting();
            else if (renderedWaiting != null) { waiting.Clear(); renderedWaiting = null; }
            if (!vm.Human || !vm.Alive || ArenaUI.InputCaptured || Keyboard.current == null || !Application.isFocused) return;
            if (Keyboard.current.tKey.wasPressedThisFrame && !vm.Meeting) { chatOpen = !chatOpen; detailsOpen = false; }
            if (Keyboard.current.eKey.wasPressedThisFrame && vm.Phase == SocialPhase.Exploration) { detailsOpen = !detailsOpen; chatOpen = false; }
            if (Keyboard.current.escapeKey.wasPressedThisFrame) { detailsOpen = chatOpen = false; }
        }
        private static void SettleIn(VisualElement panel)
        {
            if (ArenaUI.ReducedMotion) return;
            panel.experimental.animation.Start(0f, 1f, 180, (view, t) =>
                view.style.translate = new Translate(0, ArenaUI.ReducedMotion ? 0 : 7 * (1 - t), 0));
        }
        private void RenderWaiting()
        {
            if (ReferenceEquals(renderedWaiting, owner.Waiting)) return;
            renderedWaiting = owner.Waiting;
            waiting.Clear();
            foreach (var player in owner.Waiting.Players.Take(6))
            {
                var label = ArenaUI.Text((player.Ready ? "✓ " : "○ ") + player.DisplayName, "social-hud-player", waiting);
                label.tooltip = player.DisplayName + (player.Connected ? player.Ready ? " · ready" : " · not ready" : " · reconnecting");
            }
        }
        private void ShowRules()
        {
            var card = ArenaUI.OpenModal("Expedition rules"); if (card == null) return;
            ArenaUI.Text(SeatRange() + " players confirm readiness before assignments are made. Your alignment is private.", "body", card);
            ArenaUI.Text("Crew win by completing " + owner.State.TaskThreshold + " station tasks or ejecting all Impostors. An Impostor wins by living parity or unrepaired life support.", "body", card);
            ArenaUI.Text("Eliminate cooldown: " + owner.State.KillCooldownMs / 1000f + "s. Physical range and line of sight are checked by the server.", "body", card);
            ArenaUI.Text("Messages are player claims. Discuss what you observed, then confirm one final ballot or Skip.", "body", card);
            ArenaUI.Button("How to play", ArenaUI.Tutorial, "quiet", card);
        }
        private string SeatRange() => owner.Waiting.MinPlayers > 0 && owner.Waiting.MaxPlayers >= owner.Waiting.MinPlayers
            ? owner.Waiting.MinPlayers + "–" + owner.Waiting.MaxPlayers : "4–6";
        private void RenderWork()
        {
            var state = owner.TaskWork;
            ArenaUI.Show(work, state.WorkId.Length > 0);
            string remaining = state.Mechanic == SocialTaskMechanic.MaintenanceHold
                ? "Remain nearby · " + SocialViewModel.Seconds(state.DeadlineUnixMs, Now) + "s remaining"
                : Now < state.NotBeforeUnixMs ? "Sampling / settling · ready in " + SocialViewModel.Seconds(state.NotBeforeUnixMs, Now) + "s"
                : "Choose before the timer expires · " + SocialViewModel.Seconds(state.DeadlineUnixMs, Now) + "s";
            if (workTime != null) workTime.text = remaining;
            bool settled = Now >= state.NotBeforeUnixMs;
            if (ReferenceEquals(renderedWork, state) && renderedSettled == settled)
            {
                instrument?.SetClock(Now);
                return;
            }
            renderedWork = state; renderedSettled = settled;
            work.Clear(); workTime = null; instrument = null;
            if (state.WorkId.Length == 0) return;
            var task = owner.Tasks.Tasks.FirstOrDefault(t => t.TaskId == state.TaskId);
            ArenaUI.Text(TaskTitle(task), "heading", work);
            instrument = new TaskInstrument(state, task?.WorkDurationMs ?? 0);
            work.Add(instrument);
            instrument.SetClock(Now);
            workTime = ArenaUI.Text(remaining, "muted", work);
            if (state.Mechanic == SocialTaskMechanic.MaintenanceHold)
                ArenaUI.Text("Hold position beside the terminal until the gauge fills.", "body", work);
            else
            {
                if (state.StepCount > 1)
                    ArenaUI.Text("Step " + state.StepIndex + " / " + state.StepCount, "muted", work);
                SocialTaskChoice[] choices;
                if (state.Mechanic == SocialTaskMechanic.CircuitCalibration)
                {
                    ArenaUI.Text("Select the indicated circuit: " + state.RequiredChoice, "body", work);
                    choices = new[] { SocialTaskChoice.Alpha, SocialTaskChoice.Beta, SocialTaskChoice.Gamma };
                }
                else
                {
                    ArenaUI.Text("Sensor sample A: " + state.SampleA + " · B: " + (state.SampleBReady ? state.SampleB.ToString() : "sampling…"), "body", work);
                    choices = new[] { SocialTaskChoice.Rising, SocialTaskChoice.Stable, SocialTaskChoice.Falling };
                }
                var row = ArenaUI.Element("row wrap", work);
                foreach (var choice in choices)
                    ArenaUI.Button(choice.ToString(), () => owner.Submit(new SocialTaskStepCommand { Context = owner.Context(), WorkId = state.WorkId, StepRevision = state.StepRevision, Choice = choice }), "grow", row)
                        .SetEnabled(Now >= state.NotBeforeUnixMs && (state.Mechanic != SocialTaskMechanic.SensorObservation || state.SampleBReady));
            }

        }
        private static string RoomName(string id) => id switch { "main-hall" => "Main Hall", "engineering" => "Engineering", "security" => "Security", "reactor" => "Reactor", "storage" => "Storage", _ => id.Replace('-', ' ') };
        private static string TaskTitle(SocialTask task) => task == null ? "Current station work" : (task.Mechanic switch
        { SocialTaskMechanic.CircuitCalibration => "Calibrate circuits", SocialTaskMechanic.SensorObservation => "Observe sensors", _ => "Maintain station" }) + " · " + RoomName(task.RoomId);
        private static string TaskInstruction(SocialTask task) => task.Mechanic switch
        { SocialTaskMechanic.CircuitCalibration => task.StepCount + " interlocked circuit selections", SocialTaskMechanic.SensorObservation => "Compare two samples " + task.SampleDelayMs / 1000f + "s apart", _ => "Remain beside the panel for " + task.WorkDurationMs / 1000f + "s" };
        private static string Feedback(string code) => code switch
        {
            "ready_updated" => "Readiness updated.", "task_step_completed" => "Contact accepted.",
            "vote_recorded" => "Ballot recorded.", "meeting_started" => "Crew assembly called.",
            "out_of_range" => "Move closer to interact.", "not_visible" => "That target is no longer in sight.",
            "kill_cooldown" => "Eliminate is still cooling down.", "work_started" => "Work started. Stay near the panel.",
            "work_completed" => "Station work complete.", "task_completed" => "Station work complete.",
            "crew_tasks" => "Crew completed the required station work", "crew_parity" => "Impostor reached parity",
            "impostor_parity" => "Impostor reached parity", "impostor_eliminated" => "The Impostor was eliminated",
            "timeout" => "The expedition timer expired", "all_crew_eliminated" => "Crew were eliminated",
            "match_timeout" => "The expedition timer expired", "waiting_timeout" => "Not enough ready participants",
            "all_players_lost" => "The expedition ended after all participants disconnected",
            "tasks_completed" => "Crew completed the required station work", "parity" => "Impostor reached parity",
            "impostors_eliminated" => "The Impostor was eliminated", "sabotage_expired" => "Life support failed",
            _ => (code ?? "").Replace('_', ' ')
        };
        private float Distance(float x, float y) => Vector2.Distance(GetComponent<CapsuleCollider2D>().bounds.center, new Vector2(x, y));
        private void RenderActions()
        {
            var world = owner.CaptureWorld();
            string next = owner.Tasks.ServerRevision + "|" + owner.Own.ServerRevision + "|" + owner.ActiveWorkId + "|" + owner.Emergency.ServerRevision + "|" + (owner.Own.KillReadyAtUnixMs <= Now)
                + "|" + string.Join("|", world.Interactables.Select(t => t.EntityId + (Distance(t.X, t.Y) <= t.Radius))) + "|" + string.Join("|", world.Bodies.Select(b => b.BodyId + (Distance(b.X, b.Y) <= owner.State.BodyReportDistance))) + "|" + string.Join("|", world.Actors.Select(a => a.ActorId + (Distance(a.X, a.Y) <= owner.State.KillDistance)));
            if (next == actionSignature) return; actionSignature = next; actionList.Clear();
            if (owner.ActiveWorkId.Length > 0)
                ArenaUI.Button("Cancel current work", () => owner.Submit(new SocialCancelWorkCommand { Context = owner.Context(), WorkId = owner.ActiveWorkId }), "quiet", actionList);
            foreach (var terminal in world.Interactables)
            {
                if (Distance(terminal.X, terminal.Y) > terminal.Radius) continue;
                if (terminal.Kind == "meeting") ArenaUI.Button("Call meeting · console", () => owner.Submit(new SocialCallMeetingCommand { Context = owner.Context() }), "", actionList);
                if (terminal.Kind != "life-support") continue;
                if (owner.Emergency.Active && owner.Own.Alignment == SocialAlignment.Crew)
                    ArenaUI.Button("Repair life support", () => owner.Submit(new SocialRepairEmergencyCommand { Context = owner.Context(), EmergencyId = owner.Emergency.EmergencyId }), "primary", actionList);
                if (!owner.Emergency.Active && owner.Own.Alignment == SocialAlignment.Impostor)
                    ArenaUI.Button("Sabotage life support", () => owner.Submit(new SocialSabotageCommand { Context = owner.Context(), TerminalEntityId = terminal.EntityId }), "danger", actionList);
            }
            foreach (var body in world.Bodies)
                ArenaUI.Button("Report body · " + body.VictimDisplayName, () => owner.Submit(new SocialReportBodyCommand { Context = owner.Context(), BodyId = body.BodyId }), "danger", actionList).SetEnabled(Distance(body.X, body.Y) <= owner.State.BodyReportDistance);
            if (owner.Own.Alignment == SocialAlignment.Impostor)
                foreach (var actor in world.Actors)
                    ArenaUI.Button("Eliminate nearby · " + actor.DisplayName, () => owner.Submit(new SocialKillCommand { Context = owner.Context(), TargetActorId = actor.ActorId }), "danger", actionList).SetEnabled(Distance(actor.X, actor.Y) <= owner.State.KillDistance && owner.Own.KillReadyAtUnixMs <= Now);
            if (owner.ActiveWorkId.Length > 0) return;
            var nearby = world.Interactables.Where(t => Distance(t.X, t.Y) <= t.Radius)
                .Select(t => t.EntityId).ToHashSet();
            bool canStartWork = false;
            foreach (var task in owner.Tasks.Tasks.OrderByDescending(t => !t.Completed && nearby.Contains(t.TerminalEntityId)))
            {
                var row = ArenaUI.Element("participant task-row", actionList);
                ArenaUI.Text(TaskTitle(task), "task-name", row);
                ArenaUI.Text(task.Completed ? "✓ Complete" : TaskInstruction(task), "muted", row);
                if (task.Completed || !nearby.Contains(task.TerminalEntityId)) continue;
                canStartWork = true;
                ArenaUI.Button("Work at terminal", () => owner.Submit(new SocialWorkTaskCommand { Context = owner.Context(), TaskId = task.TaskId }), "primary", row);
            }
            if (!canStartWork && owner.Tasks.Tasks.Any(task => !task.Completed))
                ArenaUI.Text("Approach a terminal to begin work.", "muted", actionList);
        }
        private void RenderMeeting(SocialViewModel vm)
        {
            bool voting = vm.Phase == SocialPhase.Voting;
            if (owner.Meeting.OwnBallotSubmitted)
            {
                selection = owner.Meeting.OwnSkip ? "" : owner.Meeting.OwnCandidateActorId;
                votePending = false;
            }
            ArenaUI.Show(ballot, voting && !meetingChat || vm.Phase == SocialPhase.VoteResolution);
            bool canVote = vm.Human && vm.Alive && !owner.Meeting.OwnBallotSubmitted && !votePending;
            bool rebuild = !ReferenceEquals(renderedMeeting, owner.Meeting) || renderedCanVote != canVote;
            if (rebuild)
            {
                renderedMeeting = owner.Meeting;
                renderedCanVote = canVote;
                meetingRoster.Clear(); candidateGrid.Clear(); ballotChoices.Clear();
                foreach (var person in owner.Meeting.Participants)
                {
                    var row = ArenaUI.Element("participant row", meetingRoster);
                    AddCrewMark(row, person.ActorId);
                    var member = ArenaUI.Element("grow", row);
                    ArenaUI.Text(person.DisplayName, "body", member).tooltip = person.DisplayName;
                    ArenaUI.Text(person.Life.ToString(), "muted", member);
                    if (!voting) continue;
                    var candidate = ArenaUI.Button("", () => selection = person.ActorId, "candidate", candidateGrid);
                    AddCrewMark(candidate, person.ActorId);
                    var entry = ArenaUI.Element("grow", candidate);
                    entry.pickingMode = PickingMode.Ignore;
                    ArenaUI.Text(person.DisplayName, "ballot-name", entry).pickingMode = PickingMode.Ignore;
                    ArenaUI.Text(person.Life.ToString(), "ballot-life", entry).pickingMode = PickingMode.Ignore;
                    var mark = ArenaUI.Text("", "ballot-mark", candidate);
                    mark.pickingMode = PickingMode.Ignore;
                    ballotChoices[person.ActorId] = (candidate,mark);
                    candidate.tooltip = person.DisplayName;
                    candidate.SetEnabled(canVote && person.Life == SocialLife.Alive);
                }
                if (owner.Meeting.Resolution.Length > 0)
                {
                    var tallySheet = ArenaUI.Element("tally-sheet", candidateGrid);
                    ArenaUI.Text(owner.Meeting.Resolution == "ejected" ? Name(owner.Meeting.EjectedActorId) + " was ejected." : "No one was ejected.", "heading", tallySheet);
                    foreach (var tally in owner.Meeting.Result)
                    {
                        var row = ArenaUI.Element("row tally-row", tallySheet);
                        ArenaUI.Text(tally.CandidateActorId.Length == 0 ? "Skip" : Name(tally.CandidateActorId), "grow ballot-name", row);
                        ArenaUI.Text(tally.Votes + (tally.Votes == 1 ? " vote" : " votes"), "tally-count", row);
                    }
                }
            }
            if (rebuild || renderedSelection != selection)
            {
                renderedSelection = selection;
                foreach (var choice in ballotChoices)
                {
                    bool selected = choice.Key == selection;
                    choice.Value.button.EnableInClassList("selected", selected);
                    choice.Value.mark.text = selected ? "●" : "○";
                }
            }
            ArenaUI.Show(confirm.parent, voting);
            skip.SetEnabled(voting && canVote);
            skip.EnableInClassList("selected", selection == "");
            voteStatus.text = owner.Meeting.OwnBallotSubmitted ? "Your ballot is final." : votePending ? "Submitting ballot…" : selection == null ? "Select a participant or Skip." : "Selected: " + (selection.Length == 0 ? "Skip" : Name(selection));
            confirm.SetEnabled(voting && canVote && selection != null);
        }
        private void AddCrewMark(VisualElement parent, string actorId)
        {
            // Roster packets disclose no costume. Reuse a stitch only after the client has seen it.
            if (crewArt == null || !SocialAvatarArt.TryCosmetic(actorId, out int index)
                || index < 0 || index >= crewArt.identityMarks.Length) return;
            var patch = ArenaUI.Element("crew-stitch", parent);
            patch.pickingMode = PickingMode.Ignore;
            patch.style.backgroundImage = new StyleBackground(crewArt.identityMarks[index]);
            patch.style.unityBackgroundImageTintColor = SocialAvatarArt.Fabric(index);
        }
        private string Name(string actor) => owner.Meeting.Participants.FirstOrDefault(p => p.ActorId == actor)?.DisplayName ?? communication.DisplayName(actor);
        private void ConfirmVote()
        {
            if (selection == null || votePending || owner.Meeting.OwnBallotSubmitted || owner.State.Phase != SocialPhase.Voting) return;
            votePending = owner.Submit(new SocialCastVoteCommand { Context = owner.Context(), MeetingId = owner.Meeting.MeetingId, CandidateActorId = selection, Skip = selection.Length == 0 });
        }
        private void OnEvent(IMessage value)
        {
            if (value is SocialActionResultEvent action && action.Action == SocialAction.CastVote)
            { votePending = false; if (!action.Accepted) ArenaUI.Toast("Ballot rejected: " + action.ReasonCode); }
        }
        private void RenderSummary()
        {
            var summary = owner.Postgame.Summary; if (summary == null || summary.MatchId == summarySignature) return;
            summarySignature = summary.MatchId; result.Clear();
            bool noWinner = summary.WinningSide == SocialAlignment.Unspecified;
            ArenaUI.Text(noWinner ? "Expedition ended · no winner" : summary.WinningSide + " victory", "title", result);
            ArenaUI.Text(Feedback(summary.WinReason) + " · " + summary.DurationMs / 1000 + "s", "muted", result);
            var scroll = new ScrollView(); scroll.style.flexGrow = 1; result.Add(scroll);
            foreach (var player in summary.Players)
            {
                var row = ArenaUI.Element("row tally-row", scroll);
                var identity = ArenaUI.Element("grow", row);
                ArenaUI.Text(player.DisplayName, "ballot-name", identity).tooltip = player.DisplayName;
                ArenaUI.Text(SocialViewModel.AssignmentLabel(player.Alignment,player.Duty), "ballot-life", identity);
                var outcome = ArenaUI.Element("crew-outcome", row);
                ArenaUI.Text(noWinner ? "No team result" : player.TeamWon ? "Team won" : "Team lost", "tally-count", outcome);
                ArenaUI.Text(player.Survived ? "Survived" : player.Life.ToString(), "ballot-life", outcome);
            }
            ArenaUI.Text(summary.Kills + " eliminations · " + summary.BodyReports + " reports · " + summary.Meetings + " meetings · " + summary.Votes + " ballots", "muted", result);
            var actions = ArenaUI.Element("row", result);
            ArenaUI.Button("New expedition", () => { FindAnyObjectByType<Actor.Lobby.LobbyMenuView>()?.RequestFreshRound(); }, "primary grow gap", actions);
            ArenaUI.Button("Return to rooms", Leave, "grow", actions);
        }
        private void Escape() { detailsOpen = chatOpen = false; if (owner.State.Phase == SocialPhase.Voting) meetingChat = false; }
        private static void Leave() => FindAnyObjectByType<Actor.Lobby.LobbyMenuView>()?.Leave();
        private void SetVisible(bool visible)
        { foreach (var panel in new[] { hud, toolbar, actionSheet, chatSheet, meeting, result, death }) ArenaUI.Show(panel, visible); }
        private void OnDisable()
        {
            ArenaUI.EscapeRequested -= Escape;
            if (owner != null) owner.PermittedEvent -= OnEvent;
            chat?.Dispose(); chat = null;
            foreach (var panel in new[] { hud, toolbar, actionSheet, chatSheet, meeting, result, death }) panel?.RemoveFromHierarchy();
            hud = toolbar = actionSheet = chatSheet = meeting = result = death = null;
        }
        private void OnDestroy() => OnDisable();
#endif
    }
}
