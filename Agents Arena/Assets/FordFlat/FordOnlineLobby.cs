using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum LobbyField { None, Name, Room, Code }
        private bool onlineMenu, enteredLobby, previousRound, returnedToLobby;
        private LobbyField writingField;
        private Keyboard lobbyKeyboard;
        private string lobbyName = "Путник", newRoomName = "Вечер у брода", joinCode = "";
        private int lobbyCapacity = 6, lobbyAgents = 0, lobbyPage;
        private bool OnlineMenuOpen => onlineMenu;

        private Rect LobbyTab() => new(secondTraveller==null?57:89,8,59,MobileTouchActive?35:22);
        private static Rect LobbyPage(float width,float height)
        {
            float w=Mathf.Min(MobileTouchActive?548:372,width-12), h=Mathf.Min(294,height-10);
            return new Rect(Mathf.Floor((width-w)*.5f),Mathf.Floor((height-h)*.5f),w,h);
        }

        private void OpenOnlineMenu(FordNetSession session)
        {
            CloseCouncilDraft();
            hudHelp=false;
            onlineMenu=true;
            if (string.IsNullOrEmpty(session.RoomCode) && !session.Busy) session.RefreshRooms();
        }

        private void FollowOnlineLobby(FordNetSession session)
        {
            if (!enteredLobby)
            {
                enteredLobby=true;
                if (!Application.isBatchMode && !Application.isEditor && string.IsNullOrEmpty(session.RoomCode))
                    OpenOnlineMenu(session);
            }
            if (session.RoundStarted && !previousRound && OnlineMenuOpen) CloseOnlineMenu();
            previousRound=session.RoundStarted;
            if (!WatchFinished || !session.IsClientReady) returnedToLobby=false;
            else if (!session.RoundStarted && !returnedToLobby)
            {
                returnedToLobby=true;
                OpenOnlineMenu(session);
            }
        }

        private void CloseOnlineMenu()
        {
            EditLobbyField(LobbyField.None);
            onlineMenu=false;
            hudClosedOn=Time.frameCount;
        }

        private void EditLobbyField(LobbyField field)
        {
            if (lobbyKeyboard!=null) lobbyKeyboard.onTextInput-=TypeLobbyCharacter;
            if (!phoneCouncil) ClosePhoneKeyboard();
            writingField=field;
            if (field!=LobbyField.None && OpenPhoneKeyboard(LobbyValue(field),
                field==LobbyField.Name?"Имя путника":field==LobbyField.Room?"Название комнаты":"Код комнаты",
                field==LobbyField.Name?18:field==LobbyField.Room?32:6,field==LobbyField.Code))
            {
                lobbyKeyboard=null;
                return;
            }
            lobbyKeyboard=field==LobbyField.None ? null : Keyboard.current;
            if (lobbyKeyboard!=null) lobbyKeyboard.onTextInput+=TypeLobbyCharacter;
        }

        private string LobbyValue(LobbyField field) => field==LobbyField.Name?lobbyName:field==LobbyField.Room?newRoomName:joinCode;
        private void SetLobbyValue(string value)
        {
            if (writingField==LobbyField.Name) lobbyName=value;
            else if (writingField==LobbyField.Room) newRoomName=value;
            else if (writingField==LobbyField.Code) joinCode=value;
        }

        private void TypeLobbyCharacter(char ch)
        {
            if (writingField==LobbyField.None || char.IsControl(ch)) return;
            string value=LobbyValue(writingField);
            if (writingField==LobbyField.Code)
            {
                ch=char.ToUpperInvariant(ch);
                if (value.Length>=6 || !(ch>='A' && ch<='Z' || ch>='2' && ch<='9')) return;
            }
            else
            {
                LoadLettering();
                if (value.Length>=(writingField==LobbyField.Name?18:32) || !glyphs.ContainsKey(ch)) return;
            }
            SetLobbyValue(value+ch);
        }

        private static Rect LobbyRow(Rect page,float y) => new(page.x+12,page.y+y,page.width-24,21);
        private static Rect LobbyCol(Rect row,float x,float width) => new(row.x+x,row.y,width,row.height);

        private bool HandleOnlineMenu(FordNetSession s,float w,float h,Keyboard k,Mouse m)
        {
            if (!s || s.IsAuthority) return false;
            FollowOnlineLobby(s);
            Vector2 point=m==null ? new Vector2(-1000,-1000) : HudPoint(m.position.ReadValue(),HudScale);
            if (onlineMenu && PollPhoneKeyboard(false)) return true;
            bool click=m?.leftButton.wasPressedThisFrame==true;
#if (UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN) && !UNITY_EDITOR && !UNITY_SERVER
            if (onlineMenu && updatePage)
                return UpdateInput(LobbyPage(w,h), k?.escapeKey.wasPressedThisFrame==true || k?.f4Key.wasPressedThisFrame==true, click, point, s);
#endif
            if (k?.f4Key.wasPressedThisFrame==true || !onlineMenu && (WaitingForOnlineWorld(s) || !CouncilActive && !CraftOpen) && click && LobbyTab().Contains(point))
            {
                if (onlineMenu) CloseOnlineMenu();
                else OpenOnlineMenu(s);
                return true;
            }
            if (!onlineMenu) return false;
            var p=LobbyPage(w,h);
            var layout=new LobbyLayout(p,!FordNetSession.CanHostRooms);
#if (UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN) && !UNITY_EDITOR && !UNITY_SERVER
            if (UpdateInput(p,false,click,point,s)) return true;
#endif
            bool hit(Rect r)=>click && r.Contains(point);
            if (k?.escapeKey.wasPressedThisFrame==true || hit(layout.Close))
            { CloseOnlineMenu(); return true; }
#if UNITY_ANDROID
            if (MobileTouchActive && !s.Busy && string.IsNullOrEmpty(s.RoomCode) && hit(layout.Download))
            {
                EditLobbyField(LobbyField.None);
                Application.OpenURL("https://agents.looksmaxxing.win/downloads/ford/vigil-android.apk");
                return true;
            }
#endif
            if (k!=null && writingField!=LobbyField.None)
            {
                string value=LobbyValue(writingField);
                bool shortcut=k.leftCtrlKey.isPressed || k.rightCtrlKey.isPressed || k.leftMetaKey.isPressed || k.rightMetaKey.isPressed;
                if (shortcut && k.aKey.wasPressedThisFrame) SetLobbyValue("");
                if (shortcut && k.vKey.wasPressedThisFrame)
                {
                    string paste=GUIUtility.systemCopyBuffer;
                    if (!string.IsNullOrEmpty(paste)) foreach (char ch in paste.Substring(0,Mathf.Min(64,paste.Length))) TypeLobbyCharacter(ch);
                }
                if (k.backspaceKey.wasPressedThisFrame && value.Length>0) SetLobbyValue(value.Substring(0,value.Length-1));
                if (k.enterKey.wasPressedThisFrame || k.numpadEnterKey.wasPressedThisFrame) EditLobbyField(LobbyField.None);
            }
            if (!string.IsNullOrEmpty(s.RoomCode))
            {
                EditLobbyField(LobbyField.None);
                s.RefreshRoom();
                var room=s.RoomInfo;
                if (hit(layout.Invite)) GUIUtility.systemCopyBuffer=s.RoomCode;
                if (!WatchRunning && s.CanManageAgents)
                {
                    if (hit(layout.AgentAdd) && room.players<room.capacity) s.ChangeAgents(true);
                    if (hit(layout.AgentRemove) && room.agents>0) s.ChangeAgents(false);
                }
                if (hit(layout.Start) && NetGuest && s.CanStartLobby && room?.waitForFull!=true && !WatchRunning)
                { NetSendCommand(NetStart); CloseOnlineMenu(); }
                if (hit(layout.Leave)) { s.LeaveRoom(); lobbyPage=0; }
                return true;
            }
            if (s.Busy)
            {
                EditLobbyField(LobbyField.None);
                if (hit(layout.Leave)) { s.LeaveRoom(); lobbyPage=0; }
                return true;
            }

            var seats=layout.Seats;
            if (hit(layout.Name)) EditLobbyField(LobbyField.Name);
            else if (FordNetSession.CanHostRooms && hit(layout.Room)) EditLobbyField(LobbyField.Room);
            else if (hit(layout.Code)) EditLobbyField(LobbyField.Code);
            else if (click) EditLobbyField(LobbyField.None);
            if (FordNetSession.CanHostRooms)
            {
                if (hit(seats))
                {
                    lobbyCapacity=lobbyCapacity==8?2:lobbyCapacity+1;
                    lobbyAgents=Mathf.Min(lobbyAgents,lobbyCapacity-1);
                }
                if (hit(layout.InitialAgents)) lobbyAgents=(lobbyAgents+1)%lobbyCapacity;
                if (hit(layout.Create) && lobbyName.Trim().Length>0 && newRoomName.Trim().Length>0)
                    s.CreateRoom(newRoomName.Trim(),lobbyName.Trim(),lobbyCapacity,lobbyAgents,byInvitation:true);
            }
            if (hit(layout.Join) && joinCode.Length==6 && lobbyName.Trim().Length>0)
                s.JoinRoom(joinCode,lobbyName.Trim());
            if (hit(layout.Refresh)) s.RefreshRooms();
            int count=layout.Count;
            if (s.Rooms.Count<=lobbyPage*count) lobbyPage=0;
            for (int i=0;i<count && i+lobbyPage*count<s.Rooms.Count;i++)
            {
                var info=s.Rooms[i+lobbyPage*count];
                if (hit(layout.RoomAt(i)) && info.ready && !info.started && info.players<info.capacity && lobbyName.Trim().Length>0)
                    s.JoinRoom(info.code,lobbyName.Trim());
            }
            if (s.Rooms.Count>count && hit(layout.Next)) lobbyPage=(lobbyPage+1)%Mathf.CeilToInt(s.Rooms.Count/(float)count);
            return true;
        }

        private void LobbyButton(Rect r,string words,bool active=true)
        {
            Bar(r.x,r.y,r.width,r.height,active?HudLeather:HudSocket);
            HudCenter(r.center.x,MobileTouchActive?r.center.y-8:r.y+2,FitInk(words,r.width-4),active?HudPaper:HudMuted);
        }
        private void LobbyEntry(Rect r,LobbyField field)
        {
            Bar(r.x,r.y,r.width,r.height,HudSocket);
            Bar(r.x+1,r.yMax-2,r.width-2,1,field==writingField?HudGold:HudRim);
            string text=LobbyValue(field);
            while(text.Length>0 && HudMeasure(text)>r.width-14) text=text.Substring(1);
            HudText(r.x+4,MobileTouchActive?r.center.y-8:r.y+2,text,HudPaper);
            if (field==writingField && (Mathf.FloorToInt(Time.unscaledTime*2)&1)==0)
                Bar(r.x+5+HudMeasure(text),r.y+4,1,12,HudGold);
        }

        private void DrawOnlineMenu(float w,float h,FordNetSession s,Vector2 pointer)
        {
            var p=LobbyPage(w,h);
            var layout=new LobbyLayout(p,!FordNetSession.CanHostRooms);
            HudPanel(p);
#if (UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN) && !UNITY_EDITOR && !UNITY_SERVER
            if (updatePage) { DrawUpdate(p); return; }
            if (!s.Busy && string.IsNullOrEmpty(s.RoomCode)) LobbyButton(UpdateTab(p),"Обновления");
#endif
#if UNITY_ANDROID
            if (MobileTouchActive && !s.Busy && string.IsNullOrEmpty(s.RoomCode)) LobbyButton(layout.Download,"Обновить APK");
#endif
            HudText(p.x+13,p.y+9,"Комнаты дозора",HudGold);
            LobbyButton(layout.Close,"×");
            if (!string.IsNullOrEmpty(s.RoomCode))
            {
                HudText(p.x+13,p.y+35,"Код для друзей",HudMuted);
                LobbyButton(layout.Invite,s.RoomCode+"   ·   Копировать");
                int y=MobileTouchActive?96:81;
                for(int i=0;i<s.Peers.Length;i++)
                {
                    int peer=s.Peers[i]; float col=i<4?p.x+16:p.center.x+4;
                    HudText(col,p.y+y+Mathf.Min(19,(layout.AgentAdd.y-p.y-y-12)/4)*(i%4),FitInk(s.GetName(peer),p.width*.5f-22),peer==s.LocalPeer?HudJade:HudPaper);
                }
                var room=s.RoomInfo;
                if (!WatchRunning && room!=null)
                {
                    bool owner=FordNetSession.CanHostRooms && s.LocalPeer==s.OwnerPeer;
                    if (owner && room.agentsEnabled)
                    {
                        LobbyButton(layout.AgentAdd,"+ Агент",s.CanManageAgents && room.players<room.capacity);
                        LobbyButton(layout.AgentRemove,"− Агент",s.CanManageAgents && room.agents>0);
                    }
                    string summary=!room.agentsEnabled?"Агенты на сервере недоступны":
                        room.pendingAgents>0?"Подключаются агенты: "+room.pendingAgents:
                        !string.IsNullOrEmpty(room.agentError)?room.agentError:
                        room.agents>0?"Агентов: "+room.agents+"   ·   Серверные игроки":
                        "Серверные игроки занимают свободные места";
                    float yStatus=owner && room.agentsEnabled?layout.AgentAdd.yMax+2:layout.AgentAdd.y+3;
                    HudCenter(p.center.x,yStatus,FitInk(summary,p.width-26),HudMuted);
                }
                bool waitForFull=room?.waitForFull==true;
                bool canStart=NetGuest && s.CanStartLobby && !waitForFull && !WatchRunning;
                string start=WatchRunning?"Дозор идёт":waitForFull?
                    (s.Peers.Length==room.capacity?"Начинаем дозор…":$"Ждём игроков · {s.Peers.Length}/{room.capacity}"):
                    s.LocalPeer!=s.OwnerPeer?"Дозор созывает хозяин":
                    room?.pendingAgents>0 || s.ChangingAgents?"Ждём подключения агентов":
                    s.Peers.Length<2?"Ждём второго путника":WatchFinished?"Новый дозор":"Начать дозор";
                if (FordNetSession.CanHostRooms && !waitForFull) LobbyButton(layout.Start,start,canStart);
                else HudCenter(layout.Start.center.x,layout.Start.y+9,FitInk(start,layout.Start.width),HudMuted);
                LobbyButton(layout.Leave,"Покинуть комнату");
            }
            else if (s.Busy)
            {
                LobbyButton(layout.Leave,"Отменить подключение");
            }
            else
            {

                var label=layout.Label(LobbyField.Name); HudText(label.x,label.y,"Имя",HudMuted); LobbyEntry(layout.Name,LobbyField.Name);
                if (FordNetSession.CanHostRooms)
                {
                    var room=layout.Label(LobbyField.Room); HudText(room.x,room.y,"Комната",HudMuted); LobbyEntry(layout.Room,LobbyField.Room);
                    var capacity=layout.Seats;
                    LobbyButton(capacity,"Мест "+lobbyCapacity);
                    LobbyButton(layout.InitialAgents,"Агентов "+lobbyAgents);
                    if (capacity.Contains(pointer)) Hover("Мест в комнате","Щелчок меняет вместимость · от 2 до 8");
                    if (layout.InitialAgents.Contains(pointer)) Hover("Серверные игроки","Щелчок меняет число агентов");
                    LobbyButton(layout.Create,"Создать комнату",!s.Busy && newRoomName.Trim().Length>0 && lobbyName.Trim().Length>0);
                }
                var join=layout.Label(LobbyField.Code); HudText(join.x,join.y,"Код",HudMuted); LobbyEntry(layout.Code,LobbyField.Code);
                LobbyButton(layout.Join,MobileTouchActive?"Войти":"Войти по коду",!s.Busy && joinCode.Length==6 && lobbyName.Trim().Length>0);
                var header=layout.Header;
                HudText(header.x,header.y+3,"Открытые комнаты",HudGold);
                LobbyButton(layout.Refresh,"Обновить",!s.Busy);
                int visible=layout.Count;
                if (s.Rooms.Count==0) HudText(header.x,(MobileTouchActive?layout.RoomAt(0).y+8:header.y+31),s.Busy?"Ищем комнаты…":"Пока пусто",HudMuted);
                for(int i=0;i<visible && lobbyPage*visible+i<s.Rooms.Count;i++)
                {
                    var info=s.Rooms[lobbyPage*visible+i]; var row=layout.RoomAt(i);
                    Bar(row.x,row.y,row.width,row.height,HudSocket);
                    float textY=MobileTouchActive?row.center.y-8:row.y+2;
                    HudText(row.x+5,textY,FitInk(info.name,row.width-107),HudPaper);
                    HudText(row.xMax-100,textY,info.code,HudMuted);
                    HudText(row.xMax-38,textY,info.players+"/"+info.capacity,info.started?HudMuted:HudJade);
                }
                if (s.Rooms.Count>visible) LobbyButton(layout.Next,"Дальше");
            }
            if (!string.IsNullOrEmpty(s.Status))
                HudText(p.x+12,p.yMax-22,FitInk(s.Status,p.width-24),HudMuted);
        }
    }
}
