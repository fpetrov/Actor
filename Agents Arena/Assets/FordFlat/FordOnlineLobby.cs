using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum LobbyField { None, Name, Room, Code }
        private bool onlineMenu;
        private LobbyField writingField;
        private Keyboard lobbyKeyboard;
        private string lobbyName = "Путник", newRoomName = "Вечер у брода", joinCode = "";
        private int lobbyCapacity = 8, lobbyPage;
        private bool OnlineMenuOpen => onlineMenu;

        private Rect LobbyTab() => new(secondTraveller==null?57:89,8,59,22);
        private static Rect LobbyPage(float width,float height)
        {
            float w=Mathf.Min(372,width-12), h=Mathf.Min(294,height-10);
            return new Rect(Mathf.Floor((width-w)*.5f),Mathf.Floor((height-h)*.5f),w,h);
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
            writingField=field;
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
            Vector2 point=m==null ? new Vector2(-1000,-1000) : m.position.ReadValue()/HudScale;
            point.y=h-point.y;
            bool click=m?.leftButton.wasPressedThisFrame==true;
#if (UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN) && !UNITY_EDITOR && !UNITY_SERVER
            if (onlineMenu && updatePage)
                return UpdateInput(LobbyPage(w,h), k?.escapeKey.wasPressedThisFrame==true || k?.f4Key.wasPressedThisFrame==true, click, point, s);
#endif
            if (k?.f4Key.wasPressedThisFrame==true || !onlineMenu && (WaitingForOnlineWorld(s) || !CouncilActive && !CraftOpen) && click && LobbyTab().Contains(point))
            {
                if (onlineMenu) CloseOnlineMenu();
                else
                {
                    CloseCouncilDraft(); hudHelp=false; onlineMenu=true;
                    if (string.IsNullOrEmpty(s.RoomCode) && !s.Busy) s.RefreshRooms();
                }
                return true;
            }
            if (!onlineMenu) return false;
            var p=LobbyPage(w,h);
#if (UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN) && !UNITY_EDITOR && !UNITY_SERVER
            if (UpdateInput(p,false,click,point,s)) return true;
#endif
            bool hit(Rect r)=>click && r.Contains(point);
            if (k?.escapeKey.wasPressedThisFrame==true || hit(new Rect(p.xMax-30,p.y+6,23,20)))
            { CloseOnlineMenu(); return true; }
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
                if (hit(LobbyRow(p,55))) GUIUtility.systemCopyBuffer=s.RoomCode;
                if (hit(LobbyRow(p,p.height-78)) && NetGuest && s.IsClientReady && s.Peers.Length>=2 && s.LocalPeer==s.OwnerPeer && !WatchRunning)
                { NetSendCommand(NetStart); CloseOnlineMenu(); }
                if (hit(LobbyRow(p,p.height-50))) { s.LeaveRoom(); lobbyPage=0; }
                return true;
            }
            if (s.Busy)
            {
                EditLobbyField(LobbyField.None);
                if (hit(LobbyRow(p,p.height-50))) { s.LeaveRoom(); lobbyPage=0; }
                return true;
            }
            var label=LobbyRow(p,35); var room=LobbyRow(p,62); var join=LobbyRow(p,89);
            var seats=LobbyCol(room,room.width-105,28);
            if (hit(LobbyCol(label,62,label.width-62))) EditLobbyField(LobbyField.Name);
            else if (hit(LobbyCol(room,62,room.width-172))) EditLobbyField(LobbyField.Room);
            else if (hit(LobbyCol(join,62,join.width-143))) EditLobbyField(LobbyField.Code);
            else if (click) EditLobbyField(LobbyField.None);
            if (hit(seats)) lobbyCapacity=lobbyCapacity==8?2:lobbyCapacity+1;
            if (hit(LobbyCol(room,room.width-73,73)) && lobbyName.Trim().Length>0 && newRoomName.Trim().Length>0)
                s.CreateRoom(newRoomName.Trim(),lobbyName.Trim(),lobbyCapacity);
            if (hit(LobbyCol(join,join.width-73,73)) && joinCode.Length==6 && lobbyName.Trim().Length>0)
                s.JoinRoom(joinCode,lobbyName.Trim());
            var header=LobbyRow(p,120);
            if (hit(LobbyCol(header,header.width-79,79))) s.RefreshRooms();
            int count=VisibleRooms(p);
            if (s.Rooms.Count<=lobbyPage*count) lobbyPage=0;
            for (int i=0;i<count && i+lobbyPage*count<s.Rooms.Count;i++)
            {
                var info=s.Rooms[i+lobbyPage*count];
                if (hit(LobbyRow(p,147+i*24)) && info.ready && !info.started && info.players<info.capacity && lobbyName.Trim().Length>0)
                    s.JoinRoom(info.code,lobbyName.Trim());
            }
            if (s.Rooms.Count>count && hit(LobbyRow(p,p.height-49))) lobbyPage=(lobbyPage+1)%Mathf.CeilToInt(s.Rooms.Count/(float)count);
            return true;
        }

        private static int VisibleRooms(Rect p) => Mathf.Clamp(Mathf.FloorToInt((p.height-199)/24),1,4);
        private void LobbyButton(Rect r,string words,bool active=true)
        {
            Bar(r.x,r.y,r.width,r.height,active?HudLeather:HudSocket);
            HudCenter(r.center.x,r.y+2,FitInk(words,r.width-4),active?HudPaper:HudMuted);
        }
        private void LobbyEntry(Rect r,LobbyField field)
        {
            Bar(r.x,r.y,r.width,r.height,HudSocket);
            Bar(r.x+1,r.yMax-2,r.width-2,1,field==writingField?HudGold:HudRim);
            string text=LobbyValue(field);
            while(text.Length>0 && HudMeasure(text)>r.width-14) text=text.Substring(1);
            HudText(r.x+4,r.y+2,text,HudPaper);
            if (field==writingField && (Mathf.FloorToInt(Time.unscaledTime*2)&1)==0)
                Bar(r.x+5+HudMeasure(text),r.y+4,1,12,HudGold);
        }

        private void DrawOnlineMenu(float w,float h,FordNetSession s,Vector2 pointer)
        {
            var p=LobbyPage(w,h);
            HudPanel(p);
#if (UNITY_STANDALONE_OSX || UNITY_STANDALONE_WIN) && !UNITY_EDITOR && !UNITY_SERVER
            if (updatePage) { DrawUpdate(p); return; }
            if (!s.Busy && string.IsNullOrEmpty(s.RoomCode)) LobbyButton(UpdateTab(p),"Обновления");
#endif
            HudText(p.x+13,p.y+9,"Комнаты дозора",HudGold);
            LobbyButton(new Rect(p.xMax-30,p.y+6,23,20),"×");
            if (!string.IsNullOrEmpty(s.RoomCode))
            {
                HudText(p.x+13,p.y+35,"Код для друзей",HudMuted);
                LobbyButton(LobbyRow(p,55),s.RoomCode+"   ·   Копировать");
                int y=84;
                for(int i=0;i<s.Peers.Length;i++)
                {
                    int peer=s.Peers[i]; float col=i<4?p.x+16:p.center.x+4;
                    HudText(col,p.y+y+20*(i%4),FitInk(s.GetName(peer),p.width*.5f-22),peer==s.LocalPeer?HudJade:HudPaper);
                }
                bool canStart=NetGuest && s.IsClientReady && !WatchRunning && s.LocalPeer==s.OwnerPeer && s.Peers.Length>=2;
                LobbyButton(LobbyRow(p,p.height-78),WatchRunning?"Дозор идёт":s.LocalPeer!=s.OwnerPeer?"Дозор созывает хозяин":s.Peers.Length<2?"Ждём второго путника":"Начать дозор",canStart);
                LobbyButton(LobbyRow(p,p.height-50),"Покинуть комнату");
            }
            else if (s.Busy)
            {
                LobbyButton(LobbyRow(p,p.height-50),"Отменить подключение");
            }
            else
            {
                var label=LobbyRow(p,35); var room=LobbyRow(p,62); var join=LobbyRow(p,89);
                HudText(label.x,label.y+2,"Имя",HudMuted); LobbyEntry(LobbyCol(label,62,label.width-62),LobbyField.Name);
                HudText(room.x,room.y+2,"Комната",HudMuted); LobbyEntry(LobbyCol(room,62,room.width-172),LobbyField.Room);
                var capacity=LobbyCol(room,room.width-105,28);
                LobbyButton(capacity,lobbyCapacity.ToString());
                if (capacity.Contains(pointer)) Hover("Мест в комнате","Щелчок меняет вместимость · от 2 до 8");
                LobbyButton(LobbyCol(room,room.width-73,73),"Создать",!s.Busy && newRoomName.Trim().Length>0 && lobbyName.Trim().Length>0);
                HudText(join.x,join.y+2,"Код",HudMuted); LobbyEntry(LobbyCol(join,62,join.width-143),LobbyField.Code);
                LobbyButton(LobbyCol(join,join.width-73,73),"Войти",!s.Busy && joinCode.Length==6 && lobbyName.Trim().Length>0);
                var header=LobbyRow(p,120);
                HudText(header.x,header.y+3,"Открытые комнаты",HudGold);
                LobbyButton(LobbyCol(header,header.width-79,79),"Обновить",!s.Busy);
                int visible=VisibleRooms(p);
                if (s.Rooms.Count==0) HudText(header.x,header.y+31,s.Busy?"Ищем комнаты…":"Пока пусто",HudMuted);
                for(int i=0;i<visible && lobbyPage*visible+i<s.Rooms.Count;i++)
                {
                    var info=s.Rooms[lobbyPage*visible+i]; var row=LobbyRow(p,147+i*24);
                    Bar(row.x,row.y,row.width,row.height,HudSocket);
                    HudText(row.x+5,row.y+2,FitInk(info.name,row.width-107),HudPaper);
                    HudText(row.xMax-100,row.y+2,info.code,HudMuted);
                    HudText(row.xMax-38,row.y+2,info.players+"/"+info.capacity,info.started?HudMuted:HudJade);
                }
                if (s.Rooms.Count>visible) LobbyButton(LobbyRow(p,p.height-49),"Дальше");
            }
            if (!string.IsNullOrEmpty(s.Status))
                HudText(p.x+12,p.yMax-22,FitInk(s.Status,p.width-24),HudMuted);
        }
    }
}
