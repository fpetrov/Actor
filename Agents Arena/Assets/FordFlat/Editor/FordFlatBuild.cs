using System;
using System.Diagnostics;
using System.IO;
using Actor.Presentation.FordOrbit.Editor;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Actor.Presentation.FordFlat.Editor
{
    public static class FordFlatBuild
    {
        internal const string Scene = "Assets/FordFlat/Scenes/FordFlatVillage.unity";
        private const string Product = "Bell at the Ford 2D";
        private const string BuildFolder = "../build/ford-flat";
        private const string SecondPlayerMenu = "ACTOR/Ford/Multiplayer/Open second player";
        private const string SecondPlayerTitle = "Второй игрок";
        private static FordNetSession waitingForRoom;

        [MenuItem("ACTOR/Ford/Play Bell at the Ford")]
        public static void Play()
        {
            if (EditorApplication.isPlayingOrWillChangePlaymode || !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            EditorSceneManager.OpenScene(Scene);
            EditorApplication.EnterPlaymode();
        }

        [MenuItem("ACTOR/Ford/Build flat village for macOS")]
        public static void Build()
        {
            FordOrbitMacBuild.BuildScene(Scene, Product, "com.actor.ford.flat", "-fordFlatPlayer", BuildFolder);
        }

        [MenuItem("ACTOR/Ford/Build flat village for Windows x64")]
        public static void BuildWindows()
        {
            FordOrbitMacBuild.BuildScene(Scene, Product, "com.actor.ford.flat", "-fordWindowsPlayer",
                "../build/ford-windows", BuildTarget.StandaloneWindows64);
        }

        [MenuItem(SecondPlayerMenu, true)]
        private static bool CanOpenSecondPlayer() => !waitingForRoom;

        [MenuItem(SecondPlayerMenu)]
        public static void OpenSecondPlayer()
        {
            string project = Path.GetDirectoryName(Application.dataPath);
            string executable = Path.GetFullPath(Path.Combine(project, BuildFolder, Product + ".app", "Contents", "MacOS", Product));
            if (Application.platform != RuntimePlatform.OSXEditor || !File.Exists(executable))
            {
                EditorUtility.DisplayDialog(SecondPlayerTitle, "Для второго окна нужна сборка macOS. На Mac выберите ACTOR → Ford → Build flat village for macOS.", "OK");
                return;
            }

            var session = FordNetSession.Active;
            if (session && (session.IsAuthority || session.RoundStarted))
            {
                EditorUtility.DisplayDialog(SecondPlayerTitle, "Подключите гостя из окна игрока, пока дозор ещё не начался.", "OK");
                return;
            }

            if (session && !session.IsClientReady)
            {
                waitingForRoom = session;
                if (!session.Busy && string.IsNullOrEmpty(session.RoomCode))
                    session.CreateRoom("Дозор на двоих", "Путник", 2);

                void OnRoomUpdate()
                {
                    if (session && EditorApplication.isPlaying && session.Busy && !session.IsClientReady) return;
                    EditorApplication.update -= OnRoomUpdate;
                    waitingForRoom = null;
                    if (!session || !EditorApplication.isPlaying) return;
                    if (session.IsClientReady && !session.RoundStarted)
                        LaunchPlayer(project, executable, session);
                    else
                        EditorUtility.DisplayDialog(SecondPlayerTitle, "Не удалось подключить гостя. " + session.Status, "OK");
                }
                EditorApplication.update += OnRoomUpdate;
                return;
            }
            LaunchPlayer(project, executable, session);
        }

        private static void LaunchPlayer(string project, string executable, FordNetSession session)
        {
            bool inRoom = session && session.IsClientReady;
            var editorArgs = Environment.GetCommandLineArgs();
            string Option(string key, string fallback)
            {
                int i = Array.IndexOf(editorArgs, key);
                return i >= 0 && i + 1 < editorArgs.Length ? editorArgs[i + 1] : fallback;
            }

            string api = session ? session.BaseUrl : Option("--ford-api", FordNetSession.ProductionUrl);
            string ca = Option("--ford-dtls-ca", "");
            string log = Path.Combine(Application.temporaryCachePath, $"ford-second-{Guid.NewGuid():N}.log");
            string args = $"-screen-fullscreen 0 -screen-width 960 -screen-height 600 -logFile {Quote(log)} --ford-api {Quote(api)}";
            if (ca.Length > 0) args += " --ford-dtls-ca " + Quote(Path.GetFullPath(ca));
            if (inRoom) args += " --ford-name Гость --ford-join " + Quote(session.RoomCode);
            try
            {
                using var player = Process.Start(new ProcessStartInfo(executable, args) { UseShellExecute = false, WorkingDirectory = project });
                string join = inRoom ? $"Гость входит в комнату {session.RoomCode}." : "В новом окне нажмите F4, введите имя гостя и код комнаты из редактора.";
                UnityEngine.Debug.Log($"{join} Журнал второго игрока: {log}");
            }
            catch (Exception error)
            {
                EditorUtility.DisplayDialog(SecondPlayerTitle, "Не удалось открыть сборку. " + error.Message, "OK");
            }
        }

        private static string Quote(string arg) => "\"" + arg.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
    }
}
