using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using Actor.Presentation;

internal static class FordInstallerTests
{
    private static readonly string[] Files = {
        FordWindowsUpdateLayout.Game, FordWindowsUpdateLayout.Helper, "UnityPlayer.dll",
        "Bell at the Ford 2D_Data/globalgamemanagers", "Bell at the Ford 2D_Data/Managed/Assembly-CSharp.dll"
    };
    private static void Require(bool pass, string label)
    {
        if (!pass) throw new Exception(label);
        Console.WriteLine("PASS " + label);
    }

    private static void Reject(Action action, string label)
    {
        try { action(); } catch (IOException) { Console.WriteLine("PASS " + label); return; }
        catch (InvalidDataException) { Console.WriteLine("PASS " + label); return; }
        throw new Exception("Expected refusal: " + label);
    }

    private static string Digest(string file)
    {
        using (var sha = SHA256.Create())
        using (var stream = File.OpenRead(file))
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
    }

    private static void CheckLaunchAcknowledgement(string area)
    {
        // On the Mac build host use a tiny controlled child instead of booting a Windows VM.
        if (Environment.OSVersion.Platform == PlatformID.Win32NT) return;
        string dir = Directory.CreateDirectory(Path.Combine(area, "launch-test")).FullName;
        string exe = Path.Combine(dir, FordWindowsUpdateLayout.Game);
        File.WriteAllText(exe, "#!/bin/sh\nexit 0\n");
        using (var mode = Process.Start(new ProcessStartInfo("chmod", "+x \"" + exe + "\"") { UseShellExecute = false }))
            mode.WaitForExit();
        var method = typeof(FordUpdater).GetMethod("LaunchUpdated", BindingFlags.NonPublic | BindingFlags.Static);
        var launch = (Action<string>)Delegate.CreateDelegate(typeof(Action<string>), method);
        Reject(() => launch(dir), "early exit with status zero does not confirm a new village");
        File.WriteAllText(exe, "#!/bin/sh\nprintf x > \"$TMPDIR/FordVillageAck-$2/launched\"\nsleep 0.5\n");
        launch(dir);
        Console.WriteLine("PASS new process acknowledged the unique launch nonce");
    }

    private static int Main(string[] args)
    {
        string area = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "FordUpdateTest-" + Guid.NewGuid().ToString("N"))).FullName;
        try
        {
            string archive = Path.GetFullPath(args[0]), root = Path.Combine(area, FordWindowsUpdateLayout.Folder);
            Directory.CreateDirectory(root);
            foreach (var name in Files) {
                string old = Path.Combine(root, name);
                Directory.CreateDirectory(Path.GetDirectoryName(old));
                File.WriteAllText(old, "previous");
            }
            string inventory = Path.Combine(root, FordWindowsUpdateLayout.Inventory);
            File.WriteAllLines(inventory, new[] {FordWindowsUpdateLayout.Header}.Concat(Files.Select(n => Digest(Path.Combine(root,n)) + "\t" + n)).ToArray());
            FordWindowsUpdateLayout.Check(root, true);
            string other = Path.Combine(root, "my-notes.txt");
            File.WriteAllText(other, "keep me");
            string hash = Digest(archive);
            Reject(() => FordUpdater.Install(root, archive, hash, _ => {}), "additional personal file blocks replacement");
            Require(File.ReadAllText(other) == "keep me", "personal file preserved");
            File.Delete(other);
            string shared = Path.Combine(area, "Downloads");
            Directory.Move(root, shared);
            Reject(() => FordWindowsUpdateLayout.Check(shared, true), "generic Downloads folder is refused");
            Directory.Move(shared, root);
            bool ready = false;
            Reject(() => FordUpdater.Install(root, archive, new string('0',64), _ => {}, () => ready = true), "changed archive is refused");
            Require(!ready, "checksum failure occurs before exit handoff");
            Require(File.ReadAllText(Path.Combine(root, Files[0])) == "previous", "original remains after checksum failure");
            using (var ms = new MemoryStream())
            {
                using (var writer = new ZipArchive(ms, ZipArchiveMode.Create, true))
                    writer.CreateEntry(FordWindowsUpdateLayout.Folder + "/../outside.txt");
                ms.Position = 0;
                using (var reader = new ZipArchive(ms, ZipArchiveMode.Read))
                    Reject(() => FordUpdater.Extract(reader, area), "entry outside install root is refused");
            }
            Reject(() => FordUpdater.Install(root, archive, hash, _ => { throw new IOException("Simulated relaunch failure"); }),
                   "failed relaunch triggers rollback");
            Require(File.ReadAllText(Path.Combine(root, Files[0])) == "previous", "rollback restored exact old executable");
            string backup = FordUpdater.Install(root, archive, hash, path => {
                Require(ready,"original game closed only after successful staging");
                FordWindowsUpdateLayout.Check(path, true);
                using (var exe = File.OpenRead(Path.Combine(path, Files[0])))
                    Require(exe.ReadByte() == 'M' && exe.ReadByte() == 'Z', "relaunch sees a complete PE player");
            }, () => ready = true);
            Require(File.ReadAllText(Path.Combine(backup, Files[0])) == "previous", "successful install keeps original backup");
            Require(FordUpdater.Install(root,archive,hash,_ => {}) == backup && Directory.GetDirectories(area).Length == 2, "second update keeps one previous release");
            File.WriteAllText(Path.Combine(backup,Files[0]),"my saved change");
            string different = FordUpdater.Install(root,archive,hash,_ => {});
            Require(different != backup && File.ReadAllText(Path.Combine(backup,Files[0])) == "my saved change", "edited previous backup is preserved");
            CheckLaunchAcknowledgement(area);
            Console.WriteLine("PASS real release extraction, swap and relaunch handoff");
            return 0;
        }
        finally { Directory.Delete(area, true); }
    }
}
