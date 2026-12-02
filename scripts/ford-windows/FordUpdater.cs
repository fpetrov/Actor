// Compiled as a standalone, current-user .NET Framework executable bundled alongside the player.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;
using Actor.Presentation;

internal static class FordUpdater
{
    private static string Required(string name)
    {
        var value = Environment.GetEnvironmentVariable("FORD_UPDATE_" + name);
        if (string.IsNullOrWhiteSpace(value)) throw new InvalidDataException("Запустите обновление из игры.");
        return value;
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int MessageBox(IntPtr window, string message, string title, uint type);

    [STAThread]
    private static int Main()
    {
        bool originalExited = false;
        bool handedOff = false;
        string root = null;
        Console.OutputEncoding = new System.Text.UTF8Encoding(false);
        try
        {
            root = Path.GetFullPath(Required("DIRECTORY"));
            string archive = Path.GetFullPath(Required("ARCHIVE"));
            string digest = Required("SHA256");
            int pid = int.Parse(Required("PID"), CultureInfo.InvariantCulture);
            long start = long.Parse(Required("PROCESS_TIME"), CultureInfo.InvariantCulture);
            string mutexName;
            using (var sha = SHA256.Create())
                mutexName = "Local\\FordUpdate-" + BitConverter.ToString(sha.ComputeHash(System.Text.Encoding.UTF8.GetBytes(root.ToUpperInvariant()))).Replace("-", "");
            using (var gate = new Mutex(false, mutexName))
            {
                bool acquired;
                try { acquired = gate.WaitOne(0); }
                catch (AbandonedMutexException) { acquired = true; }
                if (!acquired) { originalExited = false; throw new IOException("Другое обновление уже выполняется."); }
                try
                {
                    using (var owner = OwnedProcess(pid, start))
                    {
                        if (owner == null) throw new IOException("Игра закрылась до начала установки.");
                        Install(root, archive, digest, LaunchUpdated, () => {
                            Console.WriteLine("READY");
                            Console.Out.Flush();
                            handedOff = true;
                            if (!owner.WaitForExit(60000))
                                throw new IOException("Игра ещё работает. Закройте её и повторите обновление.");
                            originalExited = true;
                        });
                    }
                }
                finally { gate.ReleaseMutex(); }
            }
            CleanupDownload(archive);
            return 0;
        }
        catch (Exception ex)
        {
            string message = "Обновление не установлено. " + ex.Message;
            try { File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "update.log"), ex.ToString()); } catch (IOException) { }
            if (!handedOff) { Console.WriteLine("ERROR " + ex.Message.Replace('\n',' ').Replace('\r',' ')); return 1; }
            if (originalExited && root != null)
            {
                try { FordWindowsUpdateLayout.Check(root, true); using (StartGame(root, "")) { } }
                catch (Exception recovery) { message += Environment.NewLine + recovery.Message; }
            }
            if (Environment.OSVersion.Platform == PlatformID.Win32NT)
                MessageBox(IntPtr.Zero, message, "Колокол у брода", 0x30);
            return 1;
        }
    }

    private static Process OwnedProcess(int pid, long start)
    {
        Process process;
        try { process = Process.GetProcessById(pid); } catch (ArgumentException) { return null; }
        try
        {
            if (process.StartTime.ToUniversalTime().Ticks != start)
                throw new InvalidOperationException("Предыдущий игровой процесс уже сменился.");
            return process;
        }
        catch { process.Dispose(); throw; }
    }

    private static Process StartGame(string directory, string arguments)
    {
        string game = Path.Combine(directory, FordWindowsUpdateLayout.Game);
        return Process.Start(new ProcessStartInfo(game, arguments) { WorkingDirectory = directory, UseShellExecute = false })
            ?? throw new IOException("Windows не смогла запустить игру.");
    }

    private static void LaunchUpdated(string directory)
    {
        string nonce = Guid.NewGuid().ToString("N");
        string ack = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(),"FordVillageAck-" + nonce)).FullName;
        string marker = Path.Combine(ack,"launched");
        try
        {
            using (var player = StartGame(directory, "--ford-update-launch " + nonce))
            {
                var timer = Stopwatch.StartNew();
                while (!player.WaitForExit(125))
                {
                    if (File.Exists(marker) && new FileInfo(marker).Length == 1) return;
                    if (timer.Elapsed.TotalSeconds < 120) continue;
                    player.CloseMainWindow();
                    if (!player.WaitForExit(4000)) { player.Kill(); player.WaitForExit(); }
                    break;
                }
                throw new IOException("Новая версия не подтвердила загрузку деревни. Восстанавливаем предыдущую.");
            }
        }
        finally
        {
            try { File.Delete(marker); Directory.Delete(ack, false); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
    }

    private static void Move(string from, string to)
    {
        // Windows may keep UnityPlayer.dll open briefly after the original process exits.
        for (int attempt = 0; ; attempt++)
        {
            try { Directory.Move(from, to); return; }
            catch (IOException) when (attempt < 12 && Directory.Exists(from) && !Directory.Exists(to)) { Thread.Sleep(200); }
            catch (UnauthorizedAccessException) when (attempt < 12) { Thread.Sleep(200); }
        }
    }

    internal static string Install(string root, string archive, string digest, Action<string> launch, Action ready = null)
    {
        FordWindowsUpdateLayout.Check(root, true);
        string parent = Directory.GetParent(root).FullName;
        string id = Guid.NewGuid().ToString("N");
        string stage = Path.Combine(parent, ".ford-install-" + id);
        string backup = Path.Combine(parent, FordWindowsUpdateLayout.Folder + ".previous-" + id);
        Directory.CreateDirectory(stage);
        bool movedOld = false, movedNew = false;
        try
        {
            using (var stream = new FileStream(archive, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                using (var sha = SHA256.Create())
                {
                    string actual = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
                    if (!string.Equals(actual, digest, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("Контрольная сумма архива изменилась.");
                }
                stream.Position = 0;
                using (var zip = new ZipArchive(stream, ZipArchiveMode.Read, true)) Extract(zip, stage);
            }
            FordWindowsUpdateLayout.Check(stage, false);
            if (ready != null) ready();
            FordWindowsUpdateLayout.Check(root, true);
            Move(root, backup);
            movedOld = true;
            Move(stage, root);
            movedNew = true;
            launch(root);
        }
        catch
        {
            if (movedNew) Move(root, stage);
            if (movedOld) Move(backup, root);
            throw;
        }
        finally
        {
            // Only this freshly-created staging directory belongs to the installer.
            if (Directory.Exists(stage)) DeleteOwnedStage(stage);
        }
        return KeepPrevious(root, backup);
    }

    private static string KeepPrevious(string root, string backup)
    {
        // Retain one confirmed previous release. If someone edited or added files to an
        // earlier backup, leave it alone and keep this transaction's backup separately.
        string previous = root + ".previous";
        try
        {
            File.WriteAllText(Path.Combine(backup, FordWindowsUpdateLayout.Receipt), root);
            if (Directory.Exists(previous))
            {
                FordWindowsUpdateLayout.Check(previous, false, root);
                string inventory = Path.Combine(previous, FordWindowsUpdateLayout.Inventory);
                var ownedDirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var line in File.ReadAllLines(inventory).Skip(1))
                {
                    string file = Path.Combine(previous,line.Substring(65).Replace('/',Path.DirectorySeparatorChar));
                    string dir = Path.GetDirectoryName(file);
                    FordWindowsUpdateLayout.CheckAncestors(dir);
                    File.Delete(file);
                    while (dir != previous) { ownedDirs.Add(dir); dir = Path.GetDirectoryName(dir); }
                }
                foreach (string dir in ownedDirs.OrderByDescending(d => d.Length)) Directory.Delete(dir, false);
                File.Delete(inventory);
                File.Delete(Path.Combine(previous, FordWindowsUpdateLayout.Receipt));
                Directory.Delete(previous, false);
            }
            Move(backup, previous);
            return previous;
        }
        catch (IOException) { return backup; }
        catch (InvalidDataException) { return backup; }
        catch (UnauthorizedAccessException) { return backup; }
    }

    private static void DeleteOwnedStage(string path)
    {
        // A third party might create a junction while we are staging. Never follow it.
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) return;
        foreach (var entry in Directory.EnumerateFileSystemEntries(path))
        {
            var attr = File.GetAttributes(entry);
            if ((attr & FileAttributes.ReparsePoint) != 0) continue;
            if ((attr & FileAttributes.Directory) != 0) DeleteOwnedStage(entry);
            else File.Delete(entry);
        }
        if (!Directory.EnumerateFileSystemEntries(path).Any()) Directory.Delete(path);
    }

    internal static void Extract(ZipArchive zip, string stage)
    {
        const long maxFiles = 30000, maxBytes = 3L * 1024 * 1024 * 1024;
        if (zip.Entries.Count > maxFiles) throw new InvalidDataException("Слишком много файлов в архиве.");
        string prefix = FordWindowsUpdateLayout.Folder + "/";
        long remaining = maxBytes;
        var used = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        byte[] buffer = new byte[81920];
        foreach (var item in zip.Entries)
        {
            string name = item.FullName;
            if (!name.StartsWith(prefix, StringComparison.Ordinal) || !used.Add(name) ||
                (item.ExternalAttributes & 0x400) != 0 || ((item.ExternalAttributes >> 16) & 0xf000) == 0xa000)
                throw new InvalidDataException("Некорректный путь или ссылка в архиве.");
            if (name == prefix) continue;
            string relative = name.Substring(prefix.Length);
            bool directory = relative.EndsWith("/", StringComparison.Ordinal);
            if (directory) relative = relative.Substring(0, relative.Length - 1);
            FordWindowsUpdateLayout.CheckPath(relative);
            string file = Path.Combine(stage, relative.Replace('/', Path.DirectorySeparatorChar));
            if (directory) { Directory.CreateDirectory(file); continue; }
            if (item.Length > remaining) throw new InvalidDataException("Превышен размер распакованной игры.");
            Directory.CreateDirectory(Path.GetDirectoryName(file));
            using (var source = item.Open())
            using (var target = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                long extracted = 0;
                int read;
                while ((read = source.Read(buffer, 0, buffer.Length)) != 0)
                {
                    extracted += read;
                    if (extracted > item.Length) throw new InvalidDataException("Ошибка размера файла в архиве.");
                    target.Write(buffer, 0, read);
                }
                if (extracted != item.Length) throw new InvalidDataException("Неполный файл в архиве.");
                remaining -= extracted;
            }
        }
    }

    private static void CleanupDownload(string archive)
    {
        // Keep user downloads intact. Shared release client uses unique temporary archives.
        var dir = Directory.GetParent(archive);
        Guid id;
        if (dir != null && dir.Name == "ford-updates" && Path.GetExtension(archive) == ".zip" &&
            Guid.TryParseExact(Path.GetFileNameWithoutExtension(archive), "N", out id))
        {
            try { File.Delete(archive); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }
    }
}
