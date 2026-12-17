using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using Unity.Collections;
using Unity.Netcode;
using Unity.Netcode.Transports.UTP;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.SceneManagement;

namespace Actor.Presentation
{
    [Serializable]
    public sealed class FordLobbyInfo
    {
        public string code,name;
        public int players,capacity,agents,pendingAgents;
        public int[] agentPeers;
        public bool ready,started,agentsEnabled,waitForFull;
        public string agentError;
    }

    // One authority per village. Reliable gameplay and unreliable movement use separate UTP pipelines.
    [DefaultExecutionOrder(-900)]
    public sealed class FordNetSession : MonoBehaviour
    {
        public const string ProductionUrl = "https://185.114.157.174/ford-api-v0144";
        public static FordNetSession Active { get; private set; }
        public bool IsAuthority { get; private set; }
        public bool IsClientReady { get; private set; }
        public bool IsOnline => IsAuthority || IsClientReady;
        public bool Busy { get; private set; }
        public bool RoundStarted { get; private set; }
        public int OwnerPeer { get; private set; }
        public int LocalPeer { get; private set; }
        public int[] Peers { get; private set; } = Array.Empty<int>();
        public string BaseUrl { get; set; } = ProductionUrl;
        public string Status { get; private set; } = "";
        public string RoomCode { get; private set; } = "";
        public IReadOnlyList<FordLobbyInfo> Rooms { get; private set; } = Array.Empty<FordLobbyInfo>();
        public FordLobbyInfo RoomInfo { get; private set; }
        public bool ChangingAgents { get; private set; }
        public static bool CanHostRooms => Application.platform!=RuntimePlatform.Android;
        public bool CanManageAgents => CanHostRooms && IsClientReady && LocalPeer==OwnerPeer && !RoundStarted &&
            !ChangingAgents && RoomInfo?.agentsEnabled==true;
        public bool CanStartLobby => CanHostRooms && IsClientReady && LocalPeer==OwnerPeer && !RoundStarted && !ChangingAgents &&
            Peers.Length>=2 && (RoomInfo==null || RoomInfo.pendingAgents==0 &&
                Peers.Length<=RoomInfo.players && (!RoomInfo.waitForFull || Peers.Length==RoomInfo.capacity) && (RoomInfo.agentPeers==null ||
                    Array.TrueForAll(RoomInfo.agentPeers,peer=>Array.IndexOf(Peers,peer)>=0)));
        public ulong RttMs => IsClientReady ? transport.GetCurrentRtt(NetworkManager.ServerClientId) : 0;
        public event Action<int,string> PeerJoined;
        public event Action<int> PeerLeft, PeerExpired;
        public event Action<int,byte[],int> Command, MoveInput;
        public event Action<byte[],int> State, MoveState;
        private NetworkManager manager;
        private UnityTransport transport;
        private string workerKey,callbackUrl,resumeToken;
        private int capacity,epoch,pendingAdmissions,admissionBurst;
        private float admissionWindow;
        private bool quitting,refreshing,scheduledBeat,creatorReleased;
        private float nextBeat,nextRoomRefresh;
        private bool readingRoom,authorizingStart;
        private int roomRequestVersion;
        private readonly HashSet<int> formerlyAdmitted = new();
        private readonly Dictionary<ulong,Member> members = new();
        private readonly Dictionary<int,ulong> links = new();
        private readonly Dictionary<int,string> names = new();
        private readonly List<Receipt> expiredAcks = new();
        private readonly byte[] incoming = new byte[32768];
        private const string RosterTag="ford/r", CommandTag="ford/c", StateTag="ford/s", InputTag="ford/i", MotionTag="ford/m";

        private const int RoomProtocol=4;
        [Serializable] private class Request { public int protocol=RoomProtocol,capacity,agents; public string name,playerName,resumeToken,ticket; public bool guestOnly,inviteOnly,waitForFull; }
        [Serializable] private class Admission { public string code,host,ticket,resumeToken,serverName; public int peer,port,protocol; public bool ready,secure; }
        [Serializable] private class Listings { public FordLobbyInfo[] rooms; }
        [Serializable] private class Problem { public string error; }
        [Serializable] private class Receipt { public int peer,generation; }
        [Serializable] private sealed class Member:Receipt { public string name; public bool agent,guestOnly; [NonSerialized] public float since; [NonSerialized] public int movements,commands; }
        [Serializable] private class Heartbeat { public bool started; public int owner; public Member[] seats; public Receipt[] ack; }
        [Serializable] private class BeatResult { public Receipt[] expired; }
        [Serializable] private class Roster { public bool started; public Member[] seats; public int owner; }
        internal static string Arg(string name,string fallback="")
        {
            var args=Environment.GetCommandLineArgs();
            int index=Array.IndexOf(args,name);
            return index>=0 && index+1<args.Length ? args[index+1] : fallback;
        }

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        private static void Boot()
        {
            SceneManager.sceneLoaded-=SceneLoaded;
            SceneManager.sceneLoaded+=SceneLoaded;
        }
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        private static void AttachToInitialScene() => SceneLoaded(SceneManager.GetActiveScene(),LoadSceneMode.Single);

        private static void SceneLoaded(Scene scene,LoadSceneMode mode)
        {
            if(scene.name=="FordFlatVillage") EnsureFor(scene);
            else if(Active && mode==LoadSceneMode.Single)
                Destroy(Active.gameObject);
        }
        internal static void EnsureFor(Scene scene)
        {
            if(Active || scene.name!="FordFlatVillage") return;
            new GameObject("Ford village network").AddComponent<FordNetSession>();
        }
        private void Awake()
        {
            Active=this;
            DontDestroyOnLoad(gameObject);
            BaseUrl=Arg("--ford-api",ProductionUrl).TrimEnd('/');
        }
        // The Editor can reload managed assemblies without running Awake on this surviving room.
        private void OnEnable()
        {
            if(!Active) Active=this;
        }
        private IEnumerator Start()
        {
            if(Array.IndexOf(Environment.GetCommandLineArgs(),"--ford-server")>=0)
            {
                StartAuthority();
                yield break;
            }
            yield return null;
            if(Application.isBatchMode && Arg("--control-mode")=="actor")
            {
                string admission=Environment.GetEnvironmentVariable("FORD_AGENT_ADMISSION");
                if(!string.IsNullOrEmpty(admission))
                {
                    Environment.SetEnvironmentVariable("FORD_AGENT_ADMISSION",null);
                    Busy=true;
                    yield return AcceptGrant(++epoch,JsonUtility.FromJson<Admission>(admission));
                    if(!IsClientReady) Application.Quit(4);
                    yield break;
                }
            }
            string join=Arg("--ford-join"), create=Arg("--ford-create"), name=Arg("--ford-name","Путник");
            if(join.Length!=0) JoinRoom(join,name);
            else if(create.Length!=0) CreateRoom(create,name,int.TryParse(Arg("--ford-capacity"),out int n)?n:8);
        }
        private void OnApplicationQuit() { quitting=true; }
        private void OnDestroy()
        {
            if(Active!=this) return;
            Active=null;
            quitting=true;
            if(manager)
            {
                manager.OnClientConnectedCallback-=Connected;
                manager.OnClientDisconnectCallback-=Disconnected;
                if(manager.IsListening) manager.Shutdown();
                Destroy(manager.gameObject);
            }
        }
        private void Configure()
        {
            if(manager) return;
            var host=new GameObject("Ford UDP transport");
            host.SetActive(false);
            transport=host.AddComponent<UnityTransport>();
            transport.DisconnectTimeoutMS=7000;
            transport.MaxConnectAttempts=12;
            transport.ConnectTimeoutMS=400;
            transport.MaxSendQueueSize=256*1024;
            manager=host.AddComponent<NetworkManager>();
            manager.NetworkConfig=new NetworkConfig { NetworkTransport=transport, TickRate=30, ProtocolVersion=RoomProtocol,
                EnableSceneManagement=false, ConnectionApproval=true, ForceSamePrefabs=false, ClientConnectionBufferTimeout=12 };
            manager.OnClientConnectedCallback+=Connected;
            manager.OnClientDisconnectCallback+=Disconnected;
            host.SetActive(true);
            DontDestroyOnLoad(host);
        }
        private void StartAuthority()
        {
            try
            {
                workerKey=Environment.GetEnvironmentVariable("FORD_WORKER_KEY");
                callbackUrl=Environment.GetEnvironmentVariable("FORD_CALLBACK");
                if(string.IsNullOrEmpty(workerKey) || string.IsNullOrEmpty(callbackUrl)) throw new InvalidOperationException("Missing room lease");
                RoomCode=Arg("--ford-code");
                capacity=int.Parse(Arg("--ford-capacity"));
                ushort port=ushort.Parse(Arg("--ford-port"));
                Configure();
                string cert=Environment.GetEnvironmentVariable("FORD_DTLS_CERT"), key=Environment.GetEnvironmentVariable("FORD_DTLS_KEY");
                if(!string.IsNullOrEmpty(cert) || !string.IsNullOrEmpty(key))
                {
                    transport.SetServerSecrets(File.ReadAllText(cert),File.ReadAllText(key));
                    transport.UseEncryption=true;
                }
                manager.ConnectionApprovalCallback=Approve;
                string bind = Environment.GetEnvironmentVariable("FORD_LOOPBACK_ONLY") == "1"
                    ? "127.0.0.1" : "0.0.0.0";
                transport.SetConnectionData(bind, port, bind);
                IsAuthority=manager.StartServer();
                if(!IsAuthority) throw new InvalidOperationException("Could not bind Ford UDP port");
                RegisterMessages();
                Application.targetFrameRate=60;
                Debug.Log($"FORD_AUTHORITY code={RoomCode} port={port} dtls={transport.UseEncryption}");
            }
            catch(Exception error)
            {
                Debug.LogError("Ford server bootstrap failed: "+error.Message);
                Application.Quit(4);
            }
        }
        private void Approve(NetworkManager.ConnectionApprovalRequest req, NetworkManager.ConnectionApprovalResponse reply)
        {
            reply.Approved=false;
            reply.CreatePlayerObject=false;
            float now=Time.realtimeSinceStartup;
            if(now-admissionWindow>=1) { admissionWindow=now; admissionBurst=0; }
            if(req.Payload==null || req.Payload.Length<32 || req.Payload.Length>128 || pendingAdmissions>=12 || ++admissionBurst>16)
            { reply.Reason="Недействительный билет"; return; }
            pendingAdmissions++;
            reply.Pending=true;
            StartCoroutine(Redeem(req.ClientNetworkId,Encoding.ASCII.GetString(req.Payload),reply));
        }
        private IEnumerator Redeem(ulong client,string ticket,NetworkManager.ConnectionApprovalResponse reply)
        {
            Member grant=null;
            yield return Http(callbackUrl+"/redeem",new Request{ticket=ticket},true,(json,_)=>{
                if(json!=null) grant=JsonUtility.FromJson<Member>(json);
            });
            pendingAdmissions--;
            if(!this || !manager || !manager.IsListening || !manager.PendingClients.ContainsKey(client)) yield break;
            if(grant==null || grant.peer<=0 || grant.peer>capacity || RoundStarted && !formerlyAdmitted.Contains(grant.peer))
            {
                reply.Reason="Вход в эту деревню закрыт"; reply.Pending=false; yield break;
            }
            if(links.TryGetValue(grant.peer,out ulong old) && old!=client)
            {
                // A resumed lease replaces the old UTP connection; its late disconnect cannot remove the new one.
                members.Remove(old);
                links.Remove(grant.peer);
                manager.DisconnectClient(old);
            }
            members[client]=grant;
            reply.Approved=true;
            reply.Pending=false;
        }

        public string GetName(int peer) => names.TryGetValue(peer,out string n)?n:"";
        public void SetRoundStarted(bool started)
        {
            if(!IsAuthority || RoundStarted==started) return;
            RoundStarted=started;
            BroadcastRoster();
            nextBeat=0;
        }
        private void Connected(ulong client)
        {
            if(!IsAuthority || !members.TryGetValue(client,out var person)) return;
            links[person.peer]=client;
            formerlyAdmitted.Add(person.peer);
            names[person.peer]=person.name;
            RebuildPeers();
            BroadcastRoster();
            PeerJoined?.Invoke(person.peer,person.name);
            nextBeat=0;
        }
        private void Disconnected(ulong client)
        {
            if(quitting || !this) return;
            if(IsAuthority)
            {
                if(!members.TryGetValue(client,out var person)) return;
                members.Remove(client);
                if(!links.TryGetValue(person.peer,out var current) || current!=client) return;
                links.Remove(person.peer); names.Remove(person.peer); RebuildPeers();
                PeerLeft?.Invoke(person.peer); BroadcastRoster(); nextBeat=0;
                return;
            }
            if(!IsClientReady) return;
            ResetRoomInfo();
            ResetRoster();
            if(!Busy && !string.IsNullOrEmpty(RoomCode) && !string.IsNullOrEmpty(resumeToken))
                StartCoroutine(Resume(++epoch));
        }
        private void ResetRoster()
        {
            IsClientReady=false;
            var old=Peers;
            names.Clear(); Peers=Array.Empty<int>(); OwnerPeer=0; RoundStarted=false;
            foreach(int id in old) PeerLeft?.Invoke(id);
        }
        private void RebuildPeers()
        {
            Peers=new int[names.Count]; names.Keys.CopyTo(Peers,0); Array.Sort(Peers);
            if(IsAuthority && !creatorReleased && !formerlyAdmitted.Contains(1)) OwnerPeer=1;
            else if(!names.ContainsKey(OwnerPeer))
            {
                OwnerPeer=0;
                foreach(int peer in Peers)
                {
                    if(IsAuthority && (members[links[peer]].agent || members[links[peer]].guestOnly)) continue;
                    OwnerPeer=peer;
                    break;
                }
            }
        }
        private Member[] OnlineMembers()
        {
            var peers=new Member[links.Count];
            int i=0;
            foreach(var c in links.Values) peers[i++]=members[c];
            return peers;
        }
        private void BroadcastRoster()
        {
            var data=Encoding.UTF8.GetBytes(JsonUtility.ToJson(new Roster{started=RoundStarted,seats=OnlineMembers(),owner=OwnerPeer}));
            foreach(ulong link in links.Values) Send(RosterTag,link,data,data.Length,true);
        }

        private void Update()
        {
            if(IsAuthority && !scheduledBeat && !authorizingStart && Time.realtimeSinceStartup>=nextBeat) StartCoroutine(Beat());
        }
        internal void AuthorizeWatchStart(int peer,Action begin)
        {
            if(!IsAuthority || RoundStarted || authorizingStart || peer!=OwnerPeer || Peers.Length<2) return;
            StartCoroutine(ReserveWatchStart(peer,begin));
        }
        private IEnumerator ReserveWatchStart(int peer,Action begin)
        {
            authorizingStart=true;
            while(scheduledBeat) yield return null;
            if(peer==OwnerPeer && Peers.Length>=2)
            {
                var body=new Heartbeat{owner=peer,seats=OnlineMembers()};
                yield return Http(callbackUrl+"/start",body,true,(json,_)=>{
                    if(json!=null && OwnerPeer==peer) begin();
                });
            }
            authorizingStart=false;
            nextBeat=0;
        }

        private IEnumerator Beat()
        {
            scheduledBeat=true;
            nextBeat=Time.realtimeSinceStartup+2;
            var acks=expiredAcks.ToArray();
            var body=new Heartbeat{started=RoundStarted,owner=OwnerPeer,seats=OnlineMembers(),ack=acks};
            yield return Http(callbackUrl+"/beat",body,true,(json,_)=>{
                if(json==null) return;
                foreach(var a in acks) expiredAcks.Remove(a);
                foreach(var expired in JsonUtility.FromJson<BeatResult>(json).expired??Array.Empty<Receipt>())
                {
                    if(links.TryGetValue(expired.peer,out var client) && members[client].generation==expired.generation)
                        manager.DisconnectClient(client);
                    if(expired.peer==1) creatorReleased=true;
                    if(formerlyAdmitted.Remove(expired.peer)) PeerExpired?.Invoke(expired.peer);
                    if(expired.peer==OwnerPeer && !links.ContainsKey(expired.peer)) { RebuildPeers(); BroadcastRoster(); }
                    expiredAcks.Add(expired);
                }
            });
            scheduledBeat=false;
        }
        private static bool Production(Uri uri) => uri.Scheme=="https" && uri.Host=="185.114.157.174" && uri.IsDefaultPort;
        private sealed class ProductionPin:CertificateHandler
        {
            protected override bool ValidateCertificate(byte[] certificateData)
            {
                using var hash=SHA256.Create();
                return BitConverter.ToString(hash.ComputeHash(certificateData)).Replace("-","")==FordProductionCertificate.Sha256;
            }
        }
        private IEnumerator Http(string url,object body,bool worker,Action<string,string> complete)
        {
            if(!Uri.TryCreate(url,UriKind.Absolute,out var uri) ||
                !(uri.Scheme=="https" || uri.Scheme=="http" && uri.IsLoopback))
            { complete(null,"Для адреса сервера требуется HTTPS"); yield break; }
            using var req=new UnityWebRequest(uri,body==null?"GET":"POST");
            req.downloadHandler=new DownloadHandlerBuffer();
            req.redirectLimit=0;
            if(body!=null)
            {
                req.uploadHandler=new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(body)));
                req.SetRequestHeader("Content-Type","application/json");
            }
            if(worker) req.SetRequestHeader("Authorization","Bearer "+workerKey);
            if(Production(uri)) req.certificateHandler=new ProductionPin();
            req.timeout=5;
            yield return req.SendWebRequest();
            string json=req.downloadHandler.text;
            if(req.result==UnityWebRequest.Result.Success) complete(json,null);
            else
            {
                string error=null;
                if(!string.IsNullOrEmpty(json) && json.StartsWith("{")) error=JsonUtility.FromJson<Problem>(json)?.error;
                complete(null,error??"Нет связи с деревней");
            }
        }
        public void RefreshRooms()
        {
            if(!refreshing && !IsAuthority) StartCoroutine(Refresh());
        }
        private IEnumerator Refresh()
        {
            refreshing=true;
            yield return Http(BaseUrl.TrimEnd('/')+"/rooms",null,false,(json,error)=>{
                if(json!=null) Rooms=JsonUtility.FromJson<Listings>(json).rooms??Array.Empty<FordLobbyInfo>();
                else if(!IsOnline && !Busy) Status=error;
            });
            refreshing=false;
        }
        public void RefreshRoom()
        {
            if(IsClientReady && !readingRoom && !ChangingAgents && Time.realtimeSinceStartup>=nextRoomRefresh)
                StartCoroutine(ReadRoom(epoch,RoomCode));
        }
        private IEnumerator ReadRoom(int serial,string room)
        {
            readingRoom=true;
            int requestVersion=roomRequestVersion;
            nextRoomRefresh=Time.realtimeSinceStartup+1;
            yield return Http(BaseUrl.TrimEnd('/')+"/rooms/"+room,null,false,(json,_)=>{
                if(serial==epoch && requestVersion==roomRequestVersion && !ChangingAgents && json!=null) RoomInfo=JsonUtility.FromJson<FordLobbyInfo>(json);
            });
            if(serial==epoch) readingRoom=false;
        }
        public void ChangeAgents(bool add)
        {
            if(CanManageAgents) StartCoroutine(UpdateAgents(epoch,RoomCode,resumeToken,add));
        }
        private IEnumerator UpdateAgents(int serial,string room,string token,bool add)
        {
            ChangingAgents=true;
            roomRequestVersion++;
            Status=add?"Приглашаем агента…":"Освобождаем место…";
            string route=add?"add-agent":"remove-agent";
            yield return Http(BaseUrl.TrimEnd('/')+"/rooms/"+room+"/"+route,new Request{resumeToken=token},false,(json,error)=>{
                if(serial!=epoch) return;
                if(json!=null) RoomInfo=JsonUtility.FromJson<FordLobbyInfo>(json);
                Status=error??"В деревне";
            });
            if(serial==epoch)
            {
                ChangingAgents=false;
                nextRoomRefresh=0;
            }
        }

        public void CreateRoom(string lobbyName,string playerName,int maxPlayers,int agents=0,bool byInvitation=false)
        {
            if(CanHostRooms) BeginAdmission("rooms",new Request{name=lobbyName,playerName=playerName,
                capacity=maxPlayers,agents=agents,inviteOnly=byInvitation,waitForFull=byInvitation});
        }
        public void JoinRoom(string code,string playerName)
        {
            if(string.IsNullOrWhiteSpace(code)) { Status="Введите код комнаты"; return; }
            BeginAdmission("rooms/"+UnityWebRequest.EscapeURL(code.Trim().ToUpperInvariant())+"/join",new Request{playerName=playerName,guestOnly=!CanHostRooms});
        }
        private void BeginAdmission(string route,Request body)
        {
            if(IsOnline || Busy || !string.IsNullOrEmpty(RoomCode)) return;
            StartCoroutine(Admit(++epoch,route,body));
        }
        private IEnumerator Admit(int serial,string route,Request body)
        {
            Busy=true;
            Status="Открываем ворота…";
            Admission grant=null;
            yield return Http(BaseUrl.TrimEnd('/')+"/"+route,body,false,(json,error)=>{
                if(json!=null) grant=JsonUtility.FromJson<Admission>(json);
                else if(serial==epoch) Status=error;
            });
            if(serial!=epoch)
            {
                if(grant!=null) yield return Discard(grant.code,grant.resumeToken);
                yield break;
            }
            if(grant!=null) yield return AcceptGrant(serial,grant);
            else Busy=false;
        }
        private IEnumerator AcceptGrant(int serial,Admission grant)
        {
            RoomCode=grant.code; LocalPeer=grant.peer; resumeToken=grant.resumeToken;
            yield return Connect(serial,grant);
            if(serial!=epoch) yield break;
            if(!IsClientReady)
            {
                string room=RoomCode, secret=resumeToken;
                ResetClient();
                yield return Discard(room,secret);
            }
            if(serial==epoch) Busy=false;
        }
        private IEnumerator Connect(int serial,Admission grant)
        {
            if(grant.protocol!=RoomProtocol) { Status="Обновите версию игры"; yield break; }
            if(!grant.ready)
            {
                float wait=Time.realtimeSinceStartup+28;
                while(serial==epoch && !grant.ready && Time.realtimeSinceStartup<wait)
                {
                    yield return new WaitForSecondsRealtime(.4f);
                    yield return Http(BaseUrl.TrimEnd('/')+"/rooms/"+grant.code,null,false,(json,_)=>{
                        if(json!=null) grant.ready=JsonUtility.FromJson<FordLobbyInfo>(json).ready;
                    });
                }
                if(!grant.ready) { if(serial==epoch) Status="Деревня не ответила"; yield break; }
            }
            if(serial!=epoch) yield break;
            Configure();
            if(manager.IsListening) manager.Shutdown();
            while(manager.ShutdownInProgress) yield return null;
            if(serial!=epoch) yield break;
            var endpoint=new Uri(BaseUrl);
            bool production=Production(endpoint);
            if(!endpoint.IsLoopback && !grant.secure)
            { Status="Деревня требует защищённого соединения"; yield break; }
            transport.UseEncryption=production || grant.secure;
            if(production) transport.SetClientSecrets("ford.actor",FordProductionCertificate.CaPem);
            else if(grant.secure)
            {
                string caFile=Arg("--ford-dtls-ca");
                string ca=string.IsNullOrEmpty(caFile)?null:File.ReadAllText(caFile);
                transport.SetClientSecrets(grant.serverName,ca);
            }
            transport.SetConnectionData(grant.host,(ushort)grant.port);
            manager.NetworkConfig.ConnectionData=Encoding.ASCII.GetBytes(grant.ticket);
            Status="Входим в деревню…";
            if(!manager.StartClient()) { Status="Не удалось открыть соединение"; yield break; }
            RegisterMessages();
            float deadline=Time.realtimeSinceStartup+11;
            while(serial==epoch && manager.IsListening && !IsClientReady && Time.realtimeSinceStartup<deadline) yield return null;
            if(serial!=epoch) yield break;
            if(!IsClientReady)
            {
                Status=string.IsNullOrEmpty(manager.DisconnectReason)?"Сервер деревни не ответил":manager.DisconnectReason;
                if(manager.IsListening) manager.Shutdown();
            }
        }
        private IEnumerator Resume(int serial)
        {
            Busy=true;
            Status="Возвращаемся в деревню…";
            float deadline=Time.realtimeSinceStartup+42;
            while(serial==epoch && Time.realtimeSinceStartup<deadline && !IsClientReady)
            {
                yield return new WaitForSecondsRealtime(1);
                if(serial!=epoch) yield break;
                Admission grant=null;
                yield return Http(BaseUrl.TrimEnd('/')+"/rooms/"+RoomCode+"/resume",new Request{resumeToken=resumeToken},false,
                    (json,_)=>{ if(json!=null) grant=JsonUtility.FromJson<Admission>(json); });
                if(serial!=epoch) yield break;
                if(grant!=null) yield return Connect(serial,grant);
            }
            if(serial!=epoch) yield break;
            Busy=false;
            if(!IsClientReady) { ResetClient(); Status="Время возвращения истекло"; }
        }
        public void LeaveRoom()
        {
            if(IsAuthority) return;
            epoch++;
            string room=RoomCode, secret=resumeToken;
            ResetClient(); Busy=false; Status="";
            if(!string.IsNullOrEmpty(secret)) StartCoroutine(Discard(room,secret));
        }
        private IEnumerator Discard(string room,string secret)
        {
            yield return Http(BaseUrl.TrimEnd('/')+"/rooms/"+room+"/leave",new Request{resumeToken=secret},false,(_,__)=>{});
        }
        private void ResetClient()
        {
            RoomCode=""; resumeToken=null; LocalPeer=0;
            ResetRoomInfo();
            ResetRoster();
            if(manager && manager.IsListening) manager.Shutdown();
        }

        private void ResetRoomInfo()
        {
            RoomInfo=null; ChangingAgents=readingRoom=false; nextRoomRefresh=0;
            roomRequestVersion++;
        }

        private void RegisterMessages()
        {
            var channel=manager.CustomMessagingManager;
            channel.RegisterNamedMessageHandler(RosterTag,ReceiveRoster);
            channel.RegisterNamedMessageHandler(CommandTag,(from,packet)=>ClientMessage(from,packet,false));
            channel.RegisterNamedMessageHandler(InputTag,(from,packet)=>ClientMessage(from,packet,true));
            channel.RegisterNamedMessageHandler(StateTag,(from,packet)=>AuthorityMessage(from,packet,false));
            channel.RegisterNamedMessageHandler(MotionTag,(from,packet)=>AuthorityMessage(from,packet,true));
        }
        private void ReceiveRoster(ulong from,FastBufferReader packet)
        {
            if(IsAuthority || from!=NetworkManager.ServerClientId) return;
            int n=Read(packet);
            if(n<=0 || n>4096) return;
            var roster=JsonUtility.FromJson<Roster>(Encoding.UTF8.GetString(incoming,0,n));
            if(roster?.seats==null) return;
            bool first=!IsClientReady;
            var old=Peers;
            names.Clear();
            foreach(var m in roster.seats) names[m.peer]=m.name;
            RebuildPeers(); OwnerPeer=roster.owner; RoundStarted=roster.started;
            IsClientReady=names.ContainsKey(LocalPeer);
            foreach(int id in old) if(!names.ContainsKey(id)) PeerLeft?.Invoke(id);
            foreach(int id in Peers) if(Array.IndexOf(old,id)<0) PeerJoined?.Invoke(id,names[id]);
            if(IsClientReady && first)
            {
                Status="В деревне";
                Debug.Log($"FORD_ADMITTED seat={LocalPeer} code={RoomCode}");
            }
        }
        private int Read(FastBufferReader packet)
        {
            int n=packet.Length-packet.Position;
            if(n<=0 || n>incoming.Length) return 0;
            byte[] buf=incoming;
            packet.ReadBytesSafe(ref buf,n);
            return n;
        }
        private void ClientMessage(ulong from,FastBufferReader packet,bool motion)
        {
            if(!IsAuthority || !members.TryGetValue(from,out var m) || !links.ContainsKey(m.peer)) return;
            float now=Time.realtimeSinceStartup;
            if(now-m.since>=1) { m.since=now; m.movements=0; m.commands=0; }
            if(motion ? ++m.movements>120 : ++m.commands>80) return;
            int n=Read(packet);
            if(n>0) (motion?MoveInput:Command)?.Invoke(m.peer,incoming,n);
        }
        private void AuthorityMessage(ulong from,FastBufferReader packet,bool motion)
        {
            if(IsAuthority || from!=NetworkManager.ServerClientId || !IsClientReady) return;
            int n=Read(packet);
            if(n>0) (motion?MoveState:State)?.Invoke(incoming,n);
        }
        // The isolated scenario worker exercises the normal lease resume path after a real transport loss.
        internal void DropProofConnection(int peer)
        {
            if(IsAuthority && Arg("--ford-scenario")=="village" && links.TryGetValue(peer,out ulong client))
                manager.DisconnectClient(client);
        }

        public void SendCommand(byte[] data,bool reliable=true,int length=-1)
        { if(IsClientReady) Send(CommandTag,NetworkManager.ServerClientId,data,length,reliable); }
        public void SendState(int peer,byte[] data,bool reliable=true,int length=-1)
        { if(IsAuthority && links.TryGetValue(peer,out ulong link)) Send(StateTag,link,data,length,reliable); }
        public void SendMove(byte[] data,int length=-1)
        { if(IsClientReady) Send(InputTag,NetworkManager.ServerClientId,data,length,false); }
        public void SendMoveState(int peer,byte[] data,int length=-1)
        { if(IsAuthority && links.TryGetValue(peer,out ulong link)) Send(MotionTag,link,data,length,false); }
        private void Send(string type,ulong client,byte[] bytes,int length,bool reliable)
        {
            if(bytes==null || !manager || !manager.IsListening) return;
            if(length<0) length=bytes.Length;
            if(length<1 || length>bytes.Length || length>(reliable?32768:1100)) return;
            using var writer=new FastBufferWriter(length,Allocator.Temp);
            writer.WriteBytesSafe(bytes,length);
            manager.CustomMessagingManager.SendNamedMessage(type,client,writer,reliable?
                NetworkDelivery.ReliableFragmentedSequenced:NetworkDelivery.UnreliableSequenced);
        }
    }
}
