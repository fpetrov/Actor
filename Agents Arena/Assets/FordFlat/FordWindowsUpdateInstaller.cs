#if UNITY_STANDALONE_WIN && !UNITY_EDITOR
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Actor.Presentation
{
    internal static class FordWindowsUpdateInstaller
    {
        internal static bool Start(string archive, string sha256, out string error)
        {
            error = null;
            try
            {
                using var self = Process.GetCurrentProcess();
                string executable = self.MainModule.FileName;
                if (!string.Equals(Path.GetFileName(executable), FordWindowsUpdateLayout.Game, StringComparison.OrdinalIgnoreCase))
                    throw new IOException("Для обновления запустите оригинальный исполняемый файл игры.");
                string root = Path.GetDirectoryName(executable);
                FordWindowsUpdateLayout.Check(root, true);
                foreach (var sibling in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(executable)))
                {
                    using (sibling)
                    {
                        if (sibling.Id == self.Id) continue;
                        try
                        {
                            if (string.Equals(sibling.MainModule.FileName, executable, StringComparison.OrdinalIgnoreCase))
                                throw new IOException("Закройте второе окно игры перед обновлением.");
                        }
                        catch (InvalidOperationException) { }
                        catch (System.ComponentModel.Win32Exception) { }
                    }
                }
                if (sha256 == null || sha256.Length != 64 || !sha256.All(Uri.IsHexDigit) || !File.Exists(archive))
                    throw new InvalidDataException("Загруженный архив недоступен.");
                // Both directory renames require write permission in the parent of the game.
                string parent = Directory.GetParent(root).FullName;
                string probe = Path.Combine(parent, ".ford-write-" + Guid.NewGuid().ToString("N"));
                using (new FileStream(probe, FileMode.CreateNew, FileAccess.Write, FileShare.None, 1, FileOptions.DeleteOnClose)) { }
                string work = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "FordUpdate-" + Guid.NewGuid().ToString("N"))).FullName;
                string helper = Path.Combine(work, FordWindowsUpdateLayout.Helper);
                File.Copy(Path.Combine(root, FordWindowsUpdateLayout.Helper), helper);
                var start = new ProcessStartInfo(helper) { WorkingDirectory = work, UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, StandardOutputEncoding = System.Text.Encoding.UTF8 };
                start.EnvironmentVariables["FORD_UPDATE_DIRECTORY"] = root;
                start.EnvironmentVariables["FORD_UPDATE_ARCHIVE"] = Path.GetFullPath(archive);
                start.EnvironmentVariables["FORD_UPDATE_SHA256"] = sha256;
                start.EnvironmentVariables["FORD_UPDATE_PID"] = self.Id.ToString(CultureInfo.InvariantCulture);
                start.EnvironmentVariables["FORD_UPDATE_PROCESS_TIME"] = self.StartTime.ToUniversalTime().Ticks.ToString(CultureInfo.InvariantCulture);
                using (var child = Process.Start(start))
                {
                    if (child == null) throw new IOException("Windows не запустила установщик.");
                    string result = child.StandardOutput.ReadLine();
                    if (result != "READY") throw new IOException(result != null && result.StartsWith("ERROR ", StringComparison.Ordinal) ?
                        result.Substring(6) : "Установщик не смог подготовить выпуск.");
                }
                return true;
            }
            catch (Exception ex)
            {
                error = "Не удалось подготовить обновление. " + ex.Message;
                return false;
            }
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void ConfirmVillage()
        {
            string[] args = Environment.GetCommandLineArgs();
            int index = Array.IndexOf(args, "--ford-update-launch");
            if (index < 0 || index + 1 == args.Length || !Guid.TryParseExact(args[index+1], "N", out var nonce) ||
                SceneManager.GetActiveScene().name != "FordFlatVillage") return;
            string directory = Path.Combine(Path.GetTempPath(), "FordVillageAck-" + nonce.ToString("N"));
            try
            {
                var attributes = File.GetAttributes(directory);
                if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory) return;
                using var marker = new FileStream(Path.Combine(directory, "launched"), FileMode.CreateNew, FileAccess.Write, FileShare.Read);
                marker.WriteByte(1);
            }
            catch (IOException ex) { UnityEngine.Debug.LogWarning(ex.Message); }
            catch (UnauthorizedAccessException ex) { UnityEngine.Debug.LogWarning(ex.Message); }
        }
    }
}
#endif
