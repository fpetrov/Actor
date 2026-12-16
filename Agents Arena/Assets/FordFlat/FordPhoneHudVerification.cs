#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // Shared by the Play Mode multitouch proof. Test the same hit regions used by the game
        // against a short phone, asymmetric landscape cutouts and a 4:3 tablet.
        public string VerifyPhoneHudGeometry()
        {
            void Check(bool pass,string detail)
            {
                if (!pass) throw new InvalidOperationException("Mobile HUD: "+detail);
            }
            Check(MobileTouchActive,"touch controls must be enabled");
            Rect[] surfaces={new Rect(0,0,568,320),new Rect(0,0,800,450),new Rect(80,32,2210,986),
                new Rect(91,19,826,380),new Rect(0,24,1024,744)};
            int layouts=0;
            foreach (var safe in surfaces)
            {
                float scale=PhoneHudScale(safe), w=safe.width/scale, h=safe.height/scale;
                var canvas=new Rect(0,0,w,h);
                var page=LobbyPage(w,h);
                var lobby=new LobbyLayout(page);
                void Group(Rect bounds,List<Rect> buttons)
                {
                    for (int i=0;i<buttons.Count;i++)
                    {
                        Rect target=buttons[i];
                        Check(target.width>=32 && target.height>=32,"small target "+target+" in "+safe);
                        Check(target.xMin>=bounds.xMin && target.yMin>=bounds.yMin &&
                              target.xMax<=bounds.xMax && target.yMax<=bounds.yMax,"clipped target "+target);
                        var raw=new Vector2(safe.xMin+target.center.x*scale,safe.yMax-target.center.y*scale);
                        Check((HudPointOn(safe,raw,scale)-target.center).sqrMagnitude<.001f,"pointer mapping "+target);
                        for (int j=0;j<i;j++) Check(!target.Overlaps(buttons[j]),"overlapping targets "+target+" and "+buttons[j]);
                    }
                }
                var turnLeft=WorldTurnCell(w,h,false);
                var turnRight=WorldTurnCell(w,h,true);
                var thumbControls=new List<Rect>{turnLeft,turnRight};
                for(int i=0;i<4;i++) thumbControls.Add(WorldActionCell(w,h,i));
                Group(canvas,thumbControls);
                Group(canvas,new List<Rect>{VoiceTab(),LobbyTab(),HelpTab(w)});
                var voice = new VoiceLayout(w,h,true);
                Group(voice.page,new List<Rect>{voice.Mode(0),voice.Mode(1),voice.Mode(2),voice.Mode(3),
                    voice.close,voice.audience,voice.history,voice.field,voice.send});
                Group(voice.page,new List<Rect>{voice.close,voice.prev,voice.next,voice.write});
                Check(!VoiceTab().Overlaps(new Rect((w-273)/2,38,273,38)) && !VoiceTab().Overlaps(BellDial(w)),
                    "speech tab collides with the personal order or bell");
                Check(turnLeft.xMin>w*.5f && turnRight.xMin>turnLeft.xMax,"turns must sit side-by-side on the right");
                Check(turnRight.y==turnLeft.y && WorldActionCell(w,h,3).yMin-turnLeft.yMax>=6,"action and rotation rows need a thumb gap");
                Check(turnLeft.width>=48 && turnLeft.height>=40 && w-turnLeft.xMin<=126,"turn controls must remain reachable");
                var protectedAreas=new[]{HelpTab(w),BellDial(w),new Rect(w-90,5,40,43),
                    new Rect(w-81,78,78,28),new Rect(w/2-88,6,177,29),BeltBounds(w,h),new Rect(1,h-112,108,108)};
                foreach(Rect area in protectedAreas)
                    foreach(Rect button in thumbControls)
                        Check(!area.Overlaps(button),"turn/action control overlaps the HUD at "+safe+" / "+area);
                var fields=new List<Rect>{lobby.Name,lobby.Room,lobby.Code,lobby.Seats,lobby.InitialAgents,lobby.Create,lobby.Join,
                    lobby.Refresh,lobby.Download,lobby.Close,lobby.Next};
                for (int i=0;i<lobby.Count;i++) fields.Add(lobby.RoomAt(i));
                Group(page,fields);
                var phoneGuest=new LobbyLayout(page,true);
                var guestFields=new List<Rect>{phoneGuest.Name,phoneGuest.Code,phoneGuest.Join,phoneGuest.Refresh,
                    phoneGuest.Download,phoneGuest.Close,phoneGuest.Next};
                for (int i=0;i<phoneGuest.Count;i++) guestFields.Add(phoneGuest.RoomAt(i));
                Group(page,guestFields);
                Group(page,new List<Rect>{lobby.Invite,lobby.AgentAdd,lobby.AgentRemove,lobby.Start,lobby.Leave,lobby.Close});

                var bark=CouncilBark(w,h);
                Group(bark,new List<Rect>{CouncilLine(bark),CouncilReply(bark,0),CouncilReply(bark,1),CouncilReply(bark,2)});
                for (int seats=2;seats<=8;seats++)
                {
                    var tray=CouncilTray(w,h,seats);
                    var ballots=new List<Rect>{CouncilCastButton(tray)};
                    for (int i=0;i<=seats;i++) ballots.Add(CouncilCard(tray,seats,i));
                    Group(tray,ballots);
                    Check(tray.yMin>CouncilIdentity(w).yMax,"ballot overlaps identity");
                }
                var pockets=new List<Rect>();
                var belt=BeltBounds(w,h);
                for(int i=0;i<BeltSlots;i++)
                {
                    var pocket=PocketBounds(belt,i);
                    pockets.Add(pocket);
                    Check(PocketUnder(belt,pocket.center)==i,"tap selects wrong pocket "+i);
                }
                Group(canvas,pockets);
                Check(PocketUnder(belt,belt.center+Vector2.up*70)==-1,"drop misses ground");
                var guide=HelpWindow(w,h);
                Group(guide,new List<Rect>{LeafTab(guide,0),LeafTab(guide,1),LeafTab(guide,2),HelpCloseRect(guide)});
                float boardScale=WorkPanelScale(w,h);
                float boardBottom=(WorkAreaHeight(h)+BoardHeight*boardScale)/2;
                Check(boardBottom<h-45,"worktable covers touch tools");
                layouts++;
            }
            var oldField=writingField;
            string name=lobbyName,room=newRoomName,code=joinCode;
            try
            {
                writingField=LobbyField.Name;
                ApplyPhoneLobbyText("Ёж у брода🦔"+new string('я',25));
                Check(lobbyName.Length==18 && lobbyName.StartsWith("Ёж у брода",StringComparison.Ordinal),
                    "Cyrillic name and native length limit");
                writingField=LobbyField.Code;
                ApplyPhoneLobbyText(" ab1-2вcd9f ");
                Check(joinCode=="AB2CD9","pasted room code normalization");
                writingField=LobbyField.Room;
                ApplyPhoneLobbyText(new string('А',45));
                Check(newRoomName.Length==32,"room name limit");
                Check(PhoneSpeechText("Привет\n🌿!", MeetingLetters)== "Привет!" &&
                    PhoneSpeechText("Ё<ж>", LocalLetters)=="Ёж" &&
                    PhoneSpeechText(new string('Я',100), MeetingLetters).Length==90 &&
                    PhoneSpeechText(new string('Я',100), LocalLetters).Length==80,
                    "IME composition uses distinct council and local character budgets");
            }
            finally { writingField=oldField; lobbyName=name; newRoomName=room; joinCode=code; }
            return layouts+" surfaces, right-hand turns and action rows, lobby, five pockets, 2–8 voters, speech, personal history, craft, guide and native text normalization";
        }
    }
}
#endif
