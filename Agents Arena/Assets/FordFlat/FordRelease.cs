using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace Actor.Presentation
{
    public static class FordRelease
    {
        public const string Product = "Vigil";
        public const string VersionName = "0.14.3";
        public const int Sequence = 7;
        public const string Origin = "https://agents.looksmaxxing.win/downloads/ford/";
        private const string PublicModulus = "nvNYJ4w9njAdGb7ax0nH4u/YRkQWJrCmy8H1cBLiBn6cgZDK773XuQOVsods3lhud6guwF5+cfpmkHWYSrBxUTsyv4JVPy9rwTl5v0Bk2gsi8CxIV3saPKPzbs+WDRpY3f+8uVfI50jkTEFvV7b9K6lGII+vZP2r/za0Obw04FDA4IP5Xh2GjV5Yf5tkFIq3Re4GvAaaplYGarQco26TJUxuM7vVcfg9BsZFRHQfXfZs4tCMoAKKh1d/KPttWBFusM/O5EweQF5SO9QXdCL6pMXkg8UjWjRMRvBRdJkbr0ZjPGdsN+tlhldFdcCoVFlslGTcdZahXTw/CyjMzQRBgM6Ezw4h19nIao3q8cQxNbEAMqng7Gr+So0g2VvbDJ3BI3rdfkM0YJNYcfdOzQy+agJ5+XsP25hP2XvM128R2N0Kt+z0CpUfdsyfyVtBlusmjvdH0AvHzvWEciBPElKJb84+NMCatW1GhhvEtPyKSQ76W1wON7aupec/xfI9OQI/";
        public const long MaxArchiveBytes = 768L * 1024 * 1024;
        public const int MaxManifestBytes = 2048;

        public sealed class Package
        {
            public readonly int Number;
            public readonly string Version, Sha256;
            public readonly long Bytes;
            internal Package(int number, string version, long bytes, string sha256)
            { Number = number; Version = version; Bytes = bytes; Sha256 = sha256; }
        }

        // The signed bytes include the platform and release counter. URLs are built by the client.
        public static Package ReadManifest(byte[] data, string platform)
        {
            if (data == null || data.Length > MaxManifestBytes) throw new InvalidDataException();
            string[] lines = new UTF8Encoding(false, true).GetString(data).Split('\n');
            if (lines.Length != 8 || lines[7] != "" || lines[0] != "FORD-RELEASE-1" || lines[1] != platform ||
                !int.TryParse(lines[2], NumberStyles.None, CultureInfo.InvariantCulture, out int number) || number < 1 ||
                !Regex.IsMatch(lines[3], @"\A[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}\z") ||
                !long.TryParse(lines[4], NumberStyles.None, CultureInfo.InvariantCulture, out long bytes) ||
                bytes <= 0 || bytes > MaxArchiveBytes || !Regex.IsMatch(lines[5], @"\A[0-9a-f]{64}\z"))
                throw new InvalidDataException();
            byte[] body = Encoding.ASCII.GetBytes(string.Join("\n", lines, 0, 6) + "\n");
            using var rsa = RSA.Create();
            rsa.ImportParameters(new RSAParameters {Modulus = Convert.FromBase64String(PublicModulus), Exponent = new byte[] {1,0,1}});
            if (!rsa.VerifyData(body, Convert.FromBase64String(lines[6]), HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1))
                throw new CryptographicException();
            return new Package(number, lines[3], bytes, lines[5]);
        }

        public static void CheckArchive(string path, Package package, string root)
        {
            using var stream = File.OpenRead(path);
            if (stream.Length != package.Bytes) throw new InvalidDataException();
            using var hash = SHA256.Create();
            string digest = BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
            if (digest != package.Sha256) throw new CryptographicException();
            stream.Position = 0;
            using var zip = new ZipArchive(stream, ZipArchiveMode.Read);
            if (zip.Entries.Count == 0 || zip.Entries.Count > 25000) throw new InvalidDataException();
            var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            long total = 0;
            foreach (var entry in zip.Entries)
            {
                string name = entry.FullName;
                int type = (entry.ExternalAttributes >> 16) & 0xf000;
                if (!name.StartsWith(root + "/", StringComparison.Ordinal) || name.Length > 480 ||
                    (type != 0 && type != 0x4000 && type != 0x8000) || (entry.ExternalAttributes & 0x400) != 0)
                    throw new InvalidDataException();
                string relative = name.EndsWith("/", StringComparison.Ordinal) ? name.Substring(0, name.Length-1) : name;
                if (!names.Add(relative)) throw new InvalidDataException();
                foreach (var part in relative.Split('/'))
                {
                    if (part.Length == 0 || part.EndsWith(".", StringComparison.Ordinal) || part.EndsWith(" ", StringComparison.Ordinal) ||
                        part.IndexOfAny(new[] {'\\',':','*','?','"','<','>','|'}) >= 0 || Regex.IsMatch(part, "[\\x00-\\x1F]") ||
                        Regex.IsMatch(part, @"\A(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                        throw new InvalidDataException();
                }
                if (entry.Length > 3L * 1024*1024*1024 - total) throw new InvalidDataException();
                total += entry.Length;
            }
        }
    }
}
