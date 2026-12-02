#if (UNITY_STANDALONE_WIN && !UNITY_EDITOR) || FORD_UPDATE_HELPER
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;

namespace Actor.Presentation
{
    internal static class FordWindowsUpdateLayout
    {
        internal const string Folder = "Bell at the Ford";
        internal const string Game = "Bell at the Ford 2D.exe";
        internal const string Helper = "FordUpdater.exe";
        internal const string Inventory = "FordReleaseFiles.txt";
        internal const string Receipt = "FordRollbackOrigin.txt";
        internal const string Header = "Ford Windows player files v1";
        private static readonly StringComparer Paths = StringComparer.OrdinalIgnoreCase;

        internal static void CheckPath(string relative)
        {
            if (relative.Length == 0 || relative.Length > 1024)
                throw new InvalidDataException("Некорректный путь в архиве.");
            foreach (string part in relative.Split('/'))
            {
                string stem = part.Split('.')[0].ToUpperInvariant();
                if (part.Length == 0 || part.Length > 255 || part.EndsWith(".") || part.EndsWith(" ") ||
                    part.Any(c => c < 32 || "\\:\"<>|?*".IndexOf(c) >= 0) ||
                    stem == "CON" || stem == "PRN" || stem == "AUX" || stem == "NUL" ||
                    (stem.Length == 4 && (stem.StartsWith("COM") || stem.StartsWith("LPT")) && char.IsDigit(stem[3])))
                    throw new InvalidDataException("Некорректное имя файла в архиве.");
            }
        }

        internal static void CheckAncestors(string directory)
        {
            for (var current = new DirectoryInfo(directory); current != null; current = current.Parent)
                if ((current.Attributes & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Автообновление недоступно в папке со ссылками. Распакуйте игру в обычную локальную папку.");
        }

        internal static void Check(string root, bool installed, string previousOf = null)
        {
            CheckAncestors(root);
            if (installed && !Paths.Equals(Path.GetFileName(root), Folder))
                throw new IOException("Для обновления оставьте игру в отдельной папке «" + Folder + "» из архива.");
            string marker = Path.Combine(root, Inventory);
            if (!File.Exists(marker) || (File.GetAttributes(marker) & FileAttributes.ReparsePoint) != 0 ||
                new FileInfo(marker).Length > 2 * 1024 * 1024)
                throw new IOException("Не найден список файлов установленного выпуска. Распакуйте полную сборку.");
            string[] lines = File.ReadAllLines(marker);
            if (lines.Length < 2 || lines.Length > 30000 || lines[0] != Header)
                throw new InvalidDataException("Повреждён список файлов выпуска.");
            var files = new HashSet<string>(Paths);
            var directories = new HashSet<string>(Paths);
            var hashes = new Dictionary<string, string>(Paths);
            foreach (string line in lines.Skip(1))
            {
                if (line.Length < 66 || line[64] != '\t' || !line.Take(64).All(Uri.IsHexDigit))
                    throw new InvalidDataException("Повреждён список файлов выпуска.");
                string name = line.Substring(65);
                CheckPath(name);
                if (!files.Add(name) || Paths.Equals(name, Inventory) || Paths.Equals(name, Receipt))
                    throw new InvalidDataException("Повторяющийся файл в списке выпуска.");
                hashes.Add(name, line.Substring(0, 64));
                for (int slash = name.IndexOf('/'); slash >= 0; slash = name.IndexOf('/', slash + 1))
                    directories.Add(name.Substring(0, slash));
            }
            if (!files.Contains(Game) || !files.Contains(Helper) || !files.Contains("UnityPlayer.dll") ||
                !files.Contains("Bell at the Ford 2D_Data/globalgamemanagers") ||
                !files.Contains("Bell at the Ford 2D_Data/Managed/Assembly-CSharp.dll"))
                throw new InvalidDataException("В выпуске отсутствуют обязательные файлы игры.");
            files.Add(Inventory);
            if (previousOf != null) files.Add(Receipt);
            var pending = new Stack<string>();
            pending.Push(root);
            while (pending.Count != 0)
            {
                foreach (var path in Directory.EnumerateFileSystemEntries(pending.Pop()))
                {
                    string relative = path.Substring(root.Length + 1).Replace(Path.DirectorySeparatorChar, '/');
                    FileAttributes attributes = File.GetAttributes(path);
                    bool dir = (attributes & FileAttributes.Directory) != 0;
                    if ((attributes & FileAttributes.ReparsePoint) != 0 ||
                        !(dir ? directories.Remove(relative) : files.Remove(relative)))
                        throw new IOException("В папке игры есть посторонние файлы или ссылки. Обновление остановлено.");
                    if (dir) pending.Push(path);
                    else if (previousOf != null && hashes.TryGetValue(relative, out string expected))
                    {
                        using (var hash = SHA256.Create())
                        using (var stream = File.OpenRead(path))
                            if (!Paths.Equals(BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", ""), expected))
                                throw new IOException("Предыдущая копия была изменена.");
                    }
                }
            }
            if (files.Count != 0 || directories.Count != 0)
                throw new IOException("В папке игры отсутствуют файлы выпуска. Распакуйте полную сборку.");
            if (previousOf != null && !Paths.Equals(File.ReadAllText(Path.Combine(root, Receipt)),previousOf))
                throw new IOException("Эта резервная копия принадлежит другой установке.");
        }
    }
}
#endif
