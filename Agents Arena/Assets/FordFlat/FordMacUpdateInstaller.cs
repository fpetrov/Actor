#if UNITY_STANDALONE_OSX && !UNITY_EDITOR
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Actor.Presentation
{
    internal static class FordMacUpdateInstaller
    {
        [DllImport("/usr/lib/libSystem.B.dylib", EntryPoint = "_NSGetExecutablePath")]
        private static extern int ExecutablePath(byte[] buffer, ref uint capacity);

        private static string BundlePath()
        {
            uint capacity = 0;
            ExecutablePath(null, ref capacity);
            var path = new byte[capacity];
            if (capacity == 0 || ExecutablePath(path, ref capacity) != 0)
                throw new IOException("Не удалось определить путь к приложению.");
            var executable = Encoding.UTF8.GetString(path, 0, Array.IndexOf(path, (byte)0));
            return Path.GetFullPath(Path.Combine(Path.GetDirectoryName(executable), "..", ".."));
        }

        // Called from the update worker. READY means the helper has verified and staged an entire app.
        internal static bool Start(string archive, string sha256, out string error)
        {
            try
            {
                var bundle = BundlePath();
                var start = new ProcessStartInfo(Path.Combine(bundle, "Contents", "Helpers", "FordUpdater"))
                {
                    UseShellExecute = false,
                    RedirectStandardOutput = true
                };
                string nonce = Guid.NewGuid().ToString("D");
                start.EnvironmentVariables["FORD_UPDATE_NONCE"] = nonce;
                start.EnvironmentVariables["FORD_UPDATE_ZIP"] = Path.GetFullPath(archive);
                start.EnvironmentVariables["FORD_UPDATE_SHA256"] = sha256;
                using var installer = Process.Start(start);
                if (installer == null) throw new IOException("macOS не запустила установщик.");
                var readiness = installer.StandardOutput.ReadLineAsync();
                if (!readiness.Wait(TimeSpan.FromMinutes(4)))
                {
                    installer.Kill(); // The helper cannot exchange bundles while its parent is alive.
                    if (installer.WaitForExit(5000))
                    {
                        string stage = Path.Combine(Path.GetDirectoryName(bundle), ".ford-update-" + nonce);
                        if (Directory.Exists(stage) && (File.GetAttributes(stage) & FileAttributes.ReparsePoint) == 0)
                            Directory.Delete(stage, true);
                    }
                    error = "Истекло время подготовки обновления. Ваша игра по-прежнему открыта.";
                    return false;
                }
                string result = readiness.Result;
                if (result == "READY")
                {
                    error = null;
                    return true;
                }
                error = result != null && result.StartsWith("ERROR ", StringComparison.Ordinal)
                    ? result.Substring(6) : "Не удалось подготовить новую версию.";
            }
            catch (Exception exception)
            {
                error = "Не удалось запустить обновление macOS. " + exception.Message;
            }
            return false;
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void ConfirmUpdatedVillage()
        {
            string[] args = Environment.GetCommandLineArgs();
            int key = Array.IndexOf(args, "--ford-update-launch");
            if (key < 0 || key + 1 >= args.Length || !Guid.TryParseExact(args[key + 1], "D", out Guid nonce) ||
                SceneManager.GetActiveScene().name != "FordFlatVillage") return;
            try
            {
                string parent = Path.GetDirectoryName(BundlePath());
                string stage = Path.Combine(parent, ".ford-update-" + nonce.ToString("D"));
                var attributes = File.GetAttributes(stage);
                if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory) return;
                using var marker = new FileStream(Path.Combine(stage, "launched"), FileMode.CreateNew, FileAccess.Write, FileShare.Read);
                marker.WriteByte(1);
            }
            catch (IOException exception) { UnityEngine.Debug.LogWarning(exception.Message); }
            catch (UnauthorizedAccessException exception) { UnityEngine.Debug.LogWarning(exception.Message); }
        }
    }
}
#endif
