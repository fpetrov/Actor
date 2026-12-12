#if (UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN) && !UNITY_EDITOR && !UNITY_SERVER
using System;
using System.Collections;
using System.Globalization;
using System.IO;
using System.Threading.Tasks;
using UnityEngine;
using UnityEngine.Networking;

namespace Actor.Presentation
{
    internal sealed class FordGameUpdate : MonoBehaviour
    {
#if UNITY_STANDALONE_OSX
        private const string Platform = "macos", Root = FordRelease.Product + ".app";
#else
        private const string Platform = "windows-x64", Root = FordRelease.Product;
#endif
        internal enum Stage { Check, Current, Offered, Download, Install, Failed }
        internal Stage State { get; private set; }
        internal string Message { get; private set; }
        internal int Percent { get; private set; }
        private FordRelease.Package package;
        private UnityWebRequest request;
        private bool cancelled;

        internal bool Working => request != null || State == Stage.Install;
        internal void Check()
        {
            if (Working) return;
            State = Stage.Check;
            Message = "Проверяем версию на сервере…";
            StartCoroutine(Fetch(false));
        }

        internal void Download()
        {
            if (State != Stage.Offered || Working) return;
            State = Stage.Download;
            Message = "Загружаем обновление…";
            Percent = 0;
            StartCoroutine(Fetch(true));
        }

        internal void Cancel()
        {
            if (request == null) return;
            cancelled = true;
            request.Abort();
        }

        private sealed class LimitedDownload : DownloadHandlerScript
        {
            private readonly Stream output;
            private readonly long limit;
            private long received;
            public LimitedDownload(Stream output, long limit) : base(new byte[65536])
            { this.output = output; this.limit = limit; }
            protected override bool ReceiveData(byte[] data, int length)
            {
                if (length < 0 || length > limit - received) return false;
                try { if (length > 0) output.Write(data, 0, length); received += length; return true; }
                catch (IOException) { return false; }
            }
        }

        private void Fail(string reason)
        {
            State = Stage.Failed;
            Message = reason;
        }

        private IEnumerator Fetch(bool archive)
        {
            cancelled = false;
            string file = null;
            Stream output;
            try
            {
                if (archive)
                {
                    string directory = Path.Combine(Application.temporaryCachePath, "ford-updates");
                    Directory.CreateDirectory(directory);
                    file = Path.Combine(directory, Guid.NewGuid().ToString("N") + ".zip");
                    output = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None);
                }
                else output = new MemoryStream();
            }
            catch (Exception)
            {
                Fail("Не удалось создать файл загрузки. Проверьте свободное место и права папки.");
                yield break;
            }
            try
            {
                using (output)
                {
                    string path = archive
                        ? "releases/" + package.Number.ToString(CultureInfo.InvariantCulture) + "/vigil-" + Platform + ".zip"
                        : "vigil-stable-" + Platform + ".txt";
                    using var web = new UnityWebRequest(FordRelease.Origin + path, "GET");
                    web.downloadHandler = new LimitedDownload(output, archive ? package.Bytes : FordRelease.MaxManifestBytes);
                    web.redirectLimit = 0;
                    web.timeout = archive ? 600 : 18;
                    request = web;
                    var op = web.SendWebRequest();
                    while (!op.isDone)
                    {
                        if (archive) Percent = (int)Math.Min(99, (long)web.downloadedBytes * 100 / package.Bytes);
                        yield return null;
                    }
                    if (cancelled || web.result != UnityWebRequest.Result.Success || web.responseCode != 200)
                    {
                        Fail(cancelled ? "Загрузка отменена." : "Сервер обновлений недоступен. Попробуйте ещё раз.");
                        yield break;
                    }
                    if (!archive)
                    {
                        try
                        {
                            package = FordRelease.ReadManifest(((MemoryStream)output).ToArray(), Platform);
                            if (package.Number > FordRelease.Sequence)
                            {
                                State = Stage.Offered;
                                Message = $"Доступна версия {package.Version} · {(package.Bytes + 1048575) / 1048576} МБ. После проверки игра перезапустится.";
                            }
                            else if (package.Number == FordRelease.Sequence && package.Version == FordRelease.VersionName)
                            {
                                State = Stage.Current;
                                Message = "Установлена актуальная версия.";
                            }
                            else Fail("Каталог версий отличается от установленного выпуска. Проверьте позже.");
                        }
                        catch (Exception) { Fail("Не удалось подтвердить подлинность выпуска."); }
                        yield break;
                    }
                }
                request = null;
                State = Stage.Install;
                Message = "Проверяем файлы и готовим перезапуск…";
                string verifiedFile = file;
                var job = Task.Run(() =>
                {
                    FordRelease.CheckArchive(verifiedFile, package, Root);
                    string reason;
#if UNITY_STANDALONE_OSX
                    bool started = FordMacUpdateInstaller.Start(verifiedFile, package.Sha256, out reason);
#else
                    bool started = FordWindowsUpdateInstaller.Start(verifiedFile, package.Sha256, out reason);
#endif
                    return started ? null : (string.IsNullOrEmpty(reason) ? "Не удалось установить обновление." : reason);
                });
                while (!job.IsCompleted) yield return null;
                if (job.IsFaulted)
                {
                    Debug.LogWarning("Ford update verification failed: " + job.Exception.GetBaseException().GetType().Name);
                    Fail("Архив не прошёл проверку. Установленная версия сохранена.");
                    yield break;
                }
                if (job.Result != null) { Fail(job.Result); yield break; }
#if UNITY_STANDALONE_WIN
                file = null; // The Windows helper owns the verified archive until replacement completes.
#endif
                Application.Quit();
            }
            finally
            {
                request = null;
                if (file != null)
                {
                    try { File.Delete(file); } catch (IOException) {} catch (UnauthorizedAccessException) {}
                }
            }
        }
    }

    public sealed partial class FordVillage
    {
        private FordGameUpdate gameUpdate;
        private bool updatePage;
        private static Rect UpdateTab(Rect page) => new(page.xMax - 135, page.y + 6, 100, 20);
        private static Rect UpdateAction(Rect page) => LobbyRow(page, page.height - 78);

        private bool UpdateInput(Rect page, bool escape, bool click, Vector2 point, FordNetSession session)
        {
            if (!updatePage)
            {
                if (session.Busy || !string.IsNullOrEmpty(session.RoomCode) || !click || !UpdateTab(page).Contains(point)) return false;
                EditLobbyField(LobbyField.None);
                if (!gameUpdate) gameUpdate = gameObject.AddComponent<FordGameUpdate>();
                updatePage = true;
                gameUpdate.Check();
                return true;
            }
            if (escape || click && (LobbyRow(page,page.height-50).Contains(point) ||
                                   new Rect(page.xMax-30,page.y+6,23,20).Contains(point)))
            {
                if (gameUpdate.State != FordGameUpdate.Stage.Install)
                {
                    gameUpdate.Cancel();
                    updatePage = false;
                }
            }
            else if (click && UpdateAction(page).Contains(point) && !gameUpdate.Working)
            {
                if (gameUpdate.State == FordGameUpdate.Stage.Offered) gameUpdate.Download();
                else gameUpdate.Check();
            }
            return true;
        }

        private void DrawUpdate(Rect page)
        {
            HudText(page.x+13,page.y+9,"Обновление игры",HudGold);
            HudText(page.x+13,page.y+47,FordRelease.Product+" · "+FordRelease.VersionName,HudPaper);
            DrawWrapped(page.x+13,page.y+78,gameUpdate.Message,page.width-26,HudMuted);
            if (gameUpdate.State == FordGameUpdate.Stage.Download)
            {
                float w=page.width-26;
                Bar(page.x+13,page.y+143,w,4,HudSocket);
                Bar(page.x+13,page.y+143,w*gameUpdate.Percent/100f,4,HudGold);
                HudText(page.x+13,page.y+151,gameUpdate.Percent+"%",HudPaper);
            }
            if (!gameUpdate.Working)
                LobbyButton(UpdateAction(page),gameUpdate.State == FordGameUpdate.Stage.Offered ? "Скачать и перезапустить" : "Проверить снова");
            if (gameUpdate.State != FordGameUpdate.Stage.Install)
            {
                LobbyButton(new Rect(page.xMax-30,page.y+6,23,20),"×");
                LobbyButton(LobbyRow(page,page.height-50),gameUpdate.Working ? "Отменить" : "Назад");
            }
        }
    }
}
#endif
