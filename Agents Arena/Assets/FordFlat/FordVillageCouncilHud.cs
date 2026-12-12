using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private static Texture2D councilStamps, councilPortraits;
        private const int CouncilPortraitSize = 24, CouncilPortraitColumns = 6, CouncilPortraitRows = 3;
        private int councilChoice = Uncast, councilTextKeyFrame = -1;
        private string councilDraft = "";
        private float councilWaitForVoice;
        private Keyboard councilPen;
        private bool councilJournal;
        private CouncilPhase councilHudPhase;
        private CouncilSeat councilHudOwner;
#if UNITY_EDITOR
        // The editorial window and the Game View can have different Retina sizes.
        // Capture the actual PlayerLoop surface for the input-driven Play Mode verifier.
        private Vector3 councilTestView;
        private Vector2 councilTestPointer;
#endif
        private bool CouncilTyping => councilJournal || councilPen != null || phoneCouncil || councilTextKeyFrame == Time.frameCount;
        private bool CanReadCouncil => MeetingsHeard && CouncilLocalSeat!=null &&
            (councilPhase==CouncilPhase.Discussion || councilPhase==CouncilPhase.Voting) && Listening(localResident);

        private static void DrawCouncilStamp(int stamp, float x, float y)
        {
            if (!councilStamps)
                councilStamps = Resources.Load<Texture2D>(HearthArt + (QualitySettings.activeColorSpace==ColorSpace.Linear ?
                    "CouncilStampsLinear" : "CouncilStamps"));
            GUI.DrawTextureWithTexCoords(new Rect(Mathf.Round(x),Mathf.Round(y),20,20),councilStamps,
                new Rect(stamp/7f,0,1f/7f,1));
        }

        private static Rect BellDial(float w) => new(w-102,48,66,26);
        private void DrawCouncilBellDial(float w, Vector2 pointer)
        {
            var r=BellDial(w);
            Bar(r.center.x-15,r.y-4,2,5,HudLeather);
            Bar(r.center.x+12,r.y-4,2,5,HudLeather);
            HudPanel(r);
            bool open=CouncilBellOpen;
            float swing=Mathf.Sin(Time.unscaledTime*5);
            int stamp=open ? (swing<-.55f ? 0 : swing>.55f ? 2 : 1) : 3;
            DrawCouncilStamp(stamp,r.x+3,r.y+2);
            if (open)
            {
                HudText(r.x+24,r.y+3,"Сход",HudGold);
                if (CouncilCanRing) KeyCap(r.xMax-6,r.y-3,"C");
            }
            else HudText(r.x+24,r.y+3,"Сход",HudMuted);
            Bar(r.x+25,r.y+20,32,2,HudLeather);
            Bar(r.x+25,r.y+20,Mathf.Round(32*Mathf.Clamp01(CouncilBellProgress)),2,open ? HudGold : HudRim);
            if (r.Contains(pointer))
                Hover(CouncilCanRing ? "C   Созвать сход" : "Вечерний колокол",CouncilBellHint+" · 14:53–18:00");
        }

        // Deliberately subscribe only for an open letter. The Input System delivers composed
        // Cyrillic text independently of the physical keys used to steer the camera.
        private void BeginCouncilDraft(Keyboard keys, string opening="")
        {
            if (keys==null && !MobileTouchActive) return;
            CloseCouncilDraft();
            councilDraft=opening;
            if (OpenPhoneKeyboard(opening,"Реплика у костра",MeetingLetters))
            {
                phoneCouncil=true;
                councilTextKeyFrame=Time.frameCount;
                return;
            }
            if (keys==null) return;
            councilPen=keys;
            councilPen.onTextInput+=WriteCouncilCharacter;
            councilTextKeyFrame=Time.frameCount;
        }
        private void WriteCouncilCharacter(char letter)
        {
            if (councilJournal || councilPhase!=CouncilPhase.Discussion || councilPen==null || char.IsControl(letter) ||
                councilDraft.Length>=MeetingLetters) return;
            LoadLettering();
            if (letter!='<' && letter!='>' && glyphs.ContainsKey(letter)) councilDraft+=letter;
        }
        private void CloseCouncilDraft()
        {
            councilJournal=false;
            if (phoneCouncil) { ClosePhoneKeyboard(); councilTextKeyFrame=Time.frameCount; }
            if (councilPen!=null)
            {
                councilPen.onTextInput-=WriteCouncilCharacter;
                councilTextKeyFrame=Time.frameCount;
            }
            councilPen=null;
            councilDraft="";
        }
        private void OnDisable() { CloseCouncilDraft(); CloseVoicePage(); EditLobbyField(LobbyField.None); }

        private void SendCouncilDraft()
        {
            if (string.IsNullOrWhiteSpace(councilDraft) || TryCouncilMessage(councilDraft.Trim())) CloseCouncilDraft();
        }
        private bool TryCouncilMessage(string words)
        {
            bool sent=CouncilSpeak(words);
            councilWaitForVoice=sent ? 0 : Time.unscaledTime+1.3f;
            return sent;
        }
        private static Rect CouncilBark(float w,float h) =>
            new(Mathf.Floor((w-Mathf.Min(w-18,472))*.5f), h-(MobileTouchActive?86:67), Mathf.Min(w-18,472), MobileTouchActive?78:57);
        private static Rect CouncilLine(Rect r) => new(r.x+7,r.y+5,r.width-14,MobileTouchActive?32:22);
        private static Rect CouncilReply(Rect r,int index)
        {
            float width=Mathf.Floor((r.width-20)/3);
            return new Rect(r.x+7+(width+3)*index,r.y+(MobileTouchActive?41:30),width,MobileTouchActive?32:20);
        }
        private static readonly string[] ReplyLabels={"У брода","Слышал вой","Нет улик"};
        private static readonly string[] ReplyWords={"Я был у брода. Кто шёл за мной?","За мельницей слышался вой.","Сегодня я никого не заподозрил."};
        private static readonly string[] ReplyIcons={"Focus","Fang","Hand"};

        // Keep all three top controls clear of faces and conversation bubbles,
        // including a 320-unit wide view with a second traveller.
        private static Rect CouncilJournalTab(float w) => new(7,7,w>=444 ? 104 : 34,32);
        private static Rect CouncilHeader(float w,bool identity,bool history)
        {
            float from=history ? CouncilJournalTab(w).xMax+5 : 4;
            float until=identity ? CouncilIdentity(w).x-5 : w-4;
            float width=Mathf.Min(196,until-from);
            return new Rect(Mathf.Clamp(Mathf.Round((w-width)*.5f),from,until-width),7,width,31);
        }

        private bool ReadCouncilJournal(Keyboard keys,Vector2 pointer,float w,float h,bool enter,bool click)
        {
            if (!CanReadCouncil)
            {
                if (!councilJournal) return false;
                CloseCouncilDraft();
                return true;
            }
            var press=click ? pointer : Vector2.negativeInfinity;
            bool toggle=keys?.pageUpKey.wasPressedThisFrame==true || CouncilJournalTab(w).Contains(press);
            if (!councilJournal)
            {
                if (!toggle) return false;
                voiceReading=Book(localResident).serial;
                councilJournal=true;
                return true;
            }
            // Consume even the closing click so it cannot post or cast a vote.
            var layout=new VoiceLayout(w,h,MobileTouchActive);
            if (toggle || enter || keys?.escapeKey.wasPressedThisFrame==true || layout.write.Contains(press) ||
                layout.close.Contains(press) || click && !layout.page.Contains(press))
                councilJournal=false;
            else BrowseHeard(layout,keys,press);
            return true;
        }

        private bool UpdateCouncilHudInput(Keyboard keys,Mouse mouse,float w,float h,float scale)
        {
            var pointer=mouse==null ? new Vector2(-1000,-1000) : HudPoint(mouse.position.ReadValue(),scale);
            bool click=mouse?.leftButton.wasPressedThisFrame==true;
#if UNITY_EDITOR
            councilTestView=new Vector3(w,h,scale);
            if (click) councilTestPointer=pointer;
#endif
            if (!CouncilActive)
            {
                if (councilHudPhase!=CouncilPhase.None) { CloseCouncilDraft(); councilHudPhase=CouncilPhase.None; }
                if (WatchRunning && !CraftOpen && !hudHelp && (keys?.cKey.wasPressedThisFrame==true ||
                    click && BellDial(w).Contains(pointer)) && TryRingCouncil())
                {
                    hudClosedOn=Time.frameCount;
                    return true;
                }
                return false;
            }

            if (councilHudPhase!=councilPhase || councilHudOwner!=CouncilLocalSeat)
            {
                bool reading=councilJournal;
                CloseCouncilDraft(); councilChoice=Uncast; councilWaitForVoice=0;
                councilHudPhase=councilPhase; councilHudOwner=CouncilLocalSeat;
                if (reading) return true;
            }
            if (PollPhoneKeyboard(true)) return true;
            if (keys?.f2Key.wasPressedThisFrame==true || click && secondTraveller!=null && CouncilIdentity(w).Contains(pointer))
            {
                CloseCouncilDraft();
                CouncilSwitchTraveller();
                return true;
            }
            bool enter=keys?.enterKey.wasPressedThisFrame==true || keys?.numpadEnterKey.wasPressedThisFrame==true;
            if (ReadCouncilJournal(keys,pointer,w,h,enter,click)) return true;
            var me=CouncilLocalSeat;
            if (MeetingsHeard && councilPhase==CouncilPhase.Discussion && me!=null)
            {
                var bark=CouncilBark(w,h);
                if (councilPen!=null)
                {
                    if (keys?.escapeKey.wasPressedThisFrame==true) { CloseCouncilDraft(); return true; }
                    if (enter || click && CouncilSendButton(bark).Contains(pointer)) { SendCouncilDraft(); return true; }
                    if (keys?.backspaceKey.wasPressedThisFrame==true && councilDraft.Length>0)
                        councilDraft=councilDraft.Substring(0,councilDraft.Length-1);
                    if (click && !CouncilLine(bark).Contains(pointer)) CloseCouncilDraft();
                }
                if (enter || click && CouncilLine(bark).Contains(pointer) && councilPen==null)
                {
                    if (MobileTouchActive && councilDraft.Length>0 && CouncilSendButton(bark).Contains(pointer))
                        SendCouncilDraft();
                    else BeginCouncilDraft(keys,MobileTouchActive ? councilDraft : "");
                    return true;
                }
                if (click)
                {
                    for (int i=0;i<ReplyWords.Length;i++)
                        if (CouncilReply(bark,i).Contains(pointer)) { TryCouncilMessage(ReplyWords[i]); return true; }
                    var seat=CouncilSeatAt(pointer);
                    if (seat!=null && seat!=me) BeginCouncilDraft(keys,CouncilAccusationText(seat));
                }
            }
            if (councilPhase==CouncilPhase.Voting && me!=null && me.ballot==Uncast)
            {
                var tray=CouncilTray(w,h,CouncilSeats.Count);
                if (keys!=null)
                {
                    for (int i=0;i<CouncilSeats.Count && i<9;i++)
                        if (keys[(Key)((int)Key.Digit1+i)].wasPressedThisFrame && CouncilSeats[i]!=me) councilChoice=i;
                    if (keys.digit0Key.wasPressedThisFrame) councilChoice=-1;
                }
                if (click)
                {
                    for (int i=0;i<=CouncilSeats.Count;i++)
                    {
                        if (!CouncilCard(tray,CouncilSeats.Count,i).Contains(pointer)) continue;
                        int choice=i==CouncilSeats.Count ? -1 : i;
                        if (choice>=0 && CouncilSeats[choice]==me) return true;
                        if (councilChoice==choice) CouncilVote(choice); else councilChoice=choice;
                        return true;
                    }
                }
                if ((enter || click && CouncilCastButton(tray).Contains(pointer)) && councilChoice!=Uncast)
                    CouncilVote(councilChoice);
            }
            return true;
        }

        private static Rect CouncilIdentity(float w) => new(Mathf.Floor(w)-120,7,113,36);
        private static Rect CouncilPortraitAt(float centerX,float top) =>
            new(Mathf.Round(centerX-CouncilPortraitSize*.5f),Mathf.Round(top),CouncilPortraitSize,CouncilPortraitSize);
        private static Rect CouncilIdentityPortrait(Rect badge) => CouncilPortraitAt(badge.x+18,badge.center.y-12);
        private static Rect CouncilBallotPortrait(Rect card) => CouncilPortraitAt(card.center.x,card.y+5);
        private static Rect CouncilVerdictPortrait(Rect verdict) => CouncilPortraitAt(verdict.x+25,verdict.center.y-12);
        private static Rect CouncilSendButton(Rect bark)
        {
            var line=CouncilLine(bark);
            float width=MobileTouchActive?70:46;
            return new Rect(line.xMax-width,line.y,width,line.height);
        }
        private static int CouncilColumns(float width,int seats) =>
            Mathf.Min(seats+1,Mathf.Max(2,Mathf.FloorToInt((width-14)/59)));
        private static Rect CouncilTray(float w,float h,int seats)
        {
            float wide=Mathf.Min(w-16,(seats+1)*69+14);
            int rows=Mathf.CeilToInt((seats+1)/(float)CouncilColumns(wide,seats));
            float tall=(MobileTouchActive?45:33)+rows*52;
            return new Rect(Mathf.Floor((w-wide)*.5f),h-8-tall,wide,tall);
        }
        private static Rect CouncilCard(Rect tray,int seats,int index)
        {
            int columns=CouncilColumns(tray.width,seats);
            float pitch=Mathf.Floor((tray.width-12)/columns);
            float margin=Mathf.Floor((tray.width-columns*pitch)*.5f);
            return new Rect(tray.x+margin+(index%columns)*pitch, tray.y+5+(index/columns)*52,pitch-2,50);
        }
        private static Rect CouncilCastButton(Rect tray) => new(tray.xMax-117,tray.yMax-(MobileTouchActive?37:24),111,MobileTouchActive?32:19);

        private Vector3 CouncilScreenPoint(Vector3 world)
        {
#if UNITY_ANDROID || UNITY_EDITOR
            if (mobileWorld)
            {
                var viewport = villageCamera.WorldToViewportPoint(world);
                return new Vector3(viewport.x * Screen.width, viewport.y * Screen.height, viewport.z);
            }
#endif
            return villageCamera.WorldToScreenPoint(world);
        }

        private void CouncilHead(CouncilSeat seat,out Vector2 head,out Vector2 sole)
        {
            var actor=CouncilPortraitFigure(seat.person);
            var anchor=actor.transform.position;
            var headScreen=CouncilScreenPoint(anchor+villageCamera.transform.up*.94f);
            var footScreen=CouncilScreenPoint(anchor);
            head=HudPoint(headScreen,HudScale);
            sole=HudPoint(footScreen,HudScale);
        }
        private CouncilSeat CouncilSeatAt(Vector2 pointer)
        {
            foreach (var seat in CouncilSeats)
            {
                if (!CouncilPortraitFigure(seat.person)) continue;
                CouncilHead(seat,out var head,out var sole);
                float width=Mathf.Max(14,(sole.y-head.y)*.67f);
                if (new Rect(head.x-width*.5f,head.y,width,Mathf.Max(10,sole.y-head.y)).Contains(pointer)) return seat;
            }
            return null;
        }

        private void DrawCouncilHud(float w,float h,Vector2 pointer)
        {
            var stage=councilPhase;
            string caption=stage switch {
                CouncilPhase.Ringing=>"Вечерний звон", CouncilPhase.Discussion=>"Круг у огня",
                CouncilPhase.Voting=>"Чаша голосов", _=>"Слово схода" };
            var me=CouncilLocalSeat;
            var badge=CouncilIdentity(w);
            bool showIdentity=stage!=CouncilPhase.Ringing && (me!=null || secondTraveller!=null);
            bool history=CanReadCouncil;
            var head=CouncilHeader(w,showIdentity,history);
            float top=head.x, wide=head.width;
            if (history && wide<174) caption=stage==CouncilPhase.Voting ? "Голоса" : "Сход";
            HudPanel(head);
            DrawCouncilStamp(stage==CouncilPhase.Ringing ? 1+Mathf.RoundToInt(Mathf.Sin(Time.time*9)) :
                stage==CouncilPhase.Discussion ? 4 : 5,top+6,11);
            HudText(top+30,12,FitInk(caption,wide-63),HudPaper);
            int ticks=Mathf.CeilToInt(CouncilRemaining);
            HudText(head.xMax-31,12,ticks.ToString()+"с",HudGold);
            float full=CouncilRemaining+CouncilElapsed;
            Bar(top+10,32,wide-20,1,HudLeather);
            Bar(top+10,32,Mathf.Round((wide-20)*Mathf.Clamp01(CouncilRemaining/Mathf.Max(full,.01f))),1,HudGold);
            if (stage==CouncilPhase.Ringing)
            {
                FloatingCaption(w/2,h-40,"Деревня собирается у лесного костра",HudPaper,w-20);
                return;
            }
            if (showIdentity)
            {
                HudPanel(badge);
                float textX=badge.x+35;
                if (me!=null)
                {
                    DrawCouncilFace(me,CouncilIdentityPortrait(badge));
                    HudText(textX,badge.y+(secondTraveller!=null ? 2 : 10),FitInk(me.name,badge.xMax-textX-4),HudPaper);
                }
                if (secondTraveller!=null)
                {
                    KeyCap(textX+10,badge.y+19,"F2");
                    if (badge.Contains(pointer)) Hover("Сменить путника","F2   У каждого свой голос");
                }
            }
            if (history)
            {
                var tab=CouncilJournalTab(w);
                HudPanel(tab);
                if (tab.Contains(pointer))
                {
                    Bar(tab.x+3,tab.y+3,tab.width-6,tab.height-6,HudLeather);
                    if (!MobileTouchActive) Hover("Услышано","Page Up   Журнал  ·  Стрелки   Листать");
                }
                VoiceSeal(Voice.Talk,tab.x+9,tab.y+8);
                if (tab.width>34) HudText(tab.x+29,tab.y+8,"Услышано",HudPaper);
                if (councilJournal && councilHudOwner==me && councilHudPhase==stage)
                {
                    var layout=new VoiceLayout(w,h,MobileTouchActive);
                    HudPanel(layout.page);
                    VoiceKey(layout.close,"×",pointer);
                    DrawHeardPage(layout,Book(localResident),pointer,true);
                    return;
                }
            }
            float bottom=h-14;
            if (MeetingsHeard && stage==CouncilPhase.Discussion && me!=null) bottom=CouncilBark(w,h).y-4;
            if (stage==CouncilPhase.Voting) bottom=CouncilTray(w,h,CouncilSeats.Count).y-4;
            DrawCouncilSpeech(w,bottom,stage,pointer);
            if (stage==CouncilPhase.Discussion && !MeetingsHeard)
                FloatingCaption(w/2,h-40,"Сход без реплик · затем голосование",HudMuted,w-20);
            else if (stage==CouncilPhase.Discussion && me!=null) DrawCouncilBark(w,h,pointer);
            else if (stage==CouncilPhase.Voting) DrawCouncilBallots(w,h,pointer);
            else if (stage==CouncilPhase.Verdict) DrawCouncilVerdict(w,h);
        }

        private static Rect CouncilFaceUV(int trade,int likeness)
        {
            int column=Mathf.Clamp(trade,0,CouncilPortraitColumns-1);
            int row=Mathf.Clamp(likeness,0,CouncilPortraitRows-1);
            return new Rect(column/(float)CouncilPortraitColumns,(CouncilPortraitRows-1-row)/(float)CouncilPortraitRows,
                1f/CouncilPortraitColumns,1f/CouncilPortraitRows);
        }

        private static void DrawCouncilFace(CouncilSeat seat,Rect frame)
        {
            if (!councilPortraits)
                councilPortraits=Resources.Load<Texture2D>(HearthArt+(QualitySettings.activeColorSpace==ColorSpace.Linear ?
                    "CouncilPortraitsLinear" : "CouncilPortraits"));
            GUI.DrawTextureWithTexCoords(frame,councilPortraits,CouncilFaceUV(seat.trade,seat.likeness));
        }

        private void DrawCouncilBark(float w,float h,Vector2 pointer)
        {
            var bark=CouncilBark(w,h);
            HudPanel(bark);
            if (Time.unscaledTime<councilWaitForVoice)
                FloatingCaption(w/2,bark.y-20,"Дайте прозвучать своей реплике",HudGold,bark.width);
            var line=CouncilLine(bark);
            Bar(line.x,line.y,line.width,line.height,HudSocket);
            Bar(line.x+1,line.y+1,line.width-2,1,HudRim);
            DrawCouncilStamp(4,line.x+3,line.y+1);
            bool composing=councilPen!=null || phoneCouncil || MobileTouchActive && councilDraft.Length>0;
            string words=composing ? councilDraft : "Написать у костра";
            var send=CouncilSendButton(bark);
            float room=send.x-line.x-28;
            if (composing)
                while(words.Length>0 && HudMeasure(words)>room-4) words=words.Substring(1);
            else words=FitInk(words,room);
            HudText(line.x+26,(MobileTouchActive?line.center.y-8:line.y+3),words,composing?HudPaper:HudMuted);
            if (composing && (Mathf.FloorToInt(Time.unscaledTime*2)&1)==0)
                Bar(line.x+27+HudMeasure(words),line.y+6,1,11,HudGold);
            if (MobileTouchActive && councilDraft.Length>0)
                HudCenter(send.center.x,line.center.y-8,"Сказать",HudGold);
            else KeyCap(send.center.x,line.y+4,"Enter");
            if (line.Contains(pointer))
                Hover(councilPen!=null?"Отправить реплику":"Написать у костра",councilPen!=null?"Enter   Отправить · Esc   Свернуть":"Щелчок по жителю предложит его имя для схода");
            for(int i=0;i<ReplyWords.Length;i++)
            {
                var r=CouncilReply(bark,i);
                Bar(r.x,r.y,r.width,r.height,r.Contains(pointer)?HudLeather:HudSocket);
                DrawFitting(ReplyIcons[i],r.x+3,MobileTouchActive?r.center.y-10:r.y);
                HudText(r.x+25,MobileTouchActive?r.center.y-8:r.y+1,FitInk(ReplyLabels[i],r.width-26),HudPaper);
                if (r.Contains(pointer)) Hover("Сказать",ReplyWords[i]);
            }
        }

        private void DrawCouncilBallots(float w,float h,Vector2 pointer)
        {
            int seats=CouncilSeats.Count;
            var tray=CouncilTray(w,h,seats);
            var me=CouncilLocalSeat;
            int marked=me!=null && me.ballot!=Uncast ? me.ballot : councilChoice;
            bool sealedBallot=me==null || me.ballot!=Uncast;
            HudPanel(tray);
            int cast=0;
            for(int i=0;i<=seats;i++)
            {
                bool blank=i==seats;
                var seat=blank ? null : CouncilSeats[i];
                if (seat!=null && seat.ballot!=Uncast) cast++;
                int choice=blank ? -1 : i;
                bool own=seat!=null && seat==me;
                var card=CouncilCard(tray,seats,i);
                bool selected=marked==choice;
                Color edge=selected ? HudGold : HudLeather;
                Bar(card.x+1,card.y,card.width-2,card.height,edge);
                Bar(card.x,card.y+2,card.width,card.height-4,edge);
                Bar(card.x+2,card.y+2,card.width-4,card.height-4,
                    card.Contains(pointer) && !own && !sealedBallot ? HudLeather : HudSocket);
                if (blank) DrawCouncilStamp(6,card.center.x-10,card.y+7);
                else DrawCouncilFace(seat,CouncilBallotPortrait(card));
                if (own) Diamond(card.x+8,card.y+8,HudJade);
                else HudText(card.x+4,card.y+1,blank ? "0" : seat.number.ToString(),HudMuted);
                if (selected) { Diamond(card.xMax-8,card.y+8,HudGold); Bar(card.xMax-9,card.y+7,2,1,HudInk); }
                HudCenter(card.center.x,card.y+32,FitInk(blank ? "Никто" : seat.name,card.width-4),own?HudJade:HudPaper);
                if (card.Contains(pointer))
                {
                    string hint=blank ? "Если белых камней не меньше, чем у лидера, все остаются" :
                        !string.IsNullOrEmpty(seat.spoken) ? "«"+seat.spoken+"»" : own ? "Это ваш портрет" :
                        sealedBallot ? null : selected ? "Ещё один щелчок — опустить камень" : "Выбрать для голосования";
                    Hover(blank ? "Белый камень" : seat.name+" · "+TradeNames[seat.trade],hint);
                }
            }
            var button=CouncilCastButton(tray);
            bool ready=!sealedBallot && marked!=Uncast;
            Bar(button.x,button.y,button.width,button.height,ready?HudLeather:HudSocket);
            if (ready)
            {
                if (MobileTouchActive) HudCenter(button.center.x,button.center.y-8,"Подать голос",HudGold);
                else HudText(button.x+4,button.y+1,"Подать",HudGold);
                KeyCap(button.xMax-26,button.y+2,"Enter");
            }
            else if (me!=null && sealedBallot)
                HudCenter(button.center.x,button.y+1,"Подано",HudJade);
            else HudCenter(button.center.x,button.y+1,me==null?"Наблюдение":"Выбрать",HudMuted);
            DrawCouncilStamp(5,tray.x+6,button.y-1);
            string count=cast+" / "+seats;
            HudText(tray.x+30,button.y+1,count,HudGold);
            string instruction=sealedBallot ? "Ждём остальных" : marked==Uncast ? "Кому отдать камень?" :
                marked<0 ? "Оставить всех" : "За изгнание · "+CouncilSeats[marked].name;
            float textX=tray.x+42+HudMeasure(count);
            HudText(textX,button.y+1,FitInk(instruction,button.x-textX-6),HudMuted);
        }

        private void DrawCouncilVerdict(float w,float h)
        {
            var chosen=CouncilCondemned;
            float wide=Mathf.Min(w-20,316);
            var p=new Rect(Mathf.Floor((w-wide)*.5f),h-63,wide,52);
            HudPanel(p);
            if (chosen==null) DrawCouncilStamp(6,p.x+15,p.y+16);
            else DrawCouncilFace(chosen,CouncilVerdictPortrait(p));
            int blank=0;
            foreach(var seat in CouncilSeats) if (seat.ballot==-1) blank++;
            string result=chosen==null ? "Деревня оставляет всех" : "Изгнание · "+chosen.name;
            HudText(p.x+48,p.y+6,FitInk(result,p.width-53),HudPaper);
            string tally=chosen==null ? "Белых камней · "+blank :
                (councilTied ? "Жребий · голосов "+chosen.votes : "Голосов · "+chosen.votes);
            HudText(p.x+48,p.y+28,FitInk(tally,p.width-53),HudGold);
        }

        private readonly List<Rect> councilBubbles=new();
        private sealed class CouncilLetter
        {
            public string words;
            public float limit, widest;
            public readonly List<string> lines=new();
        }
        private readonly List<CouncilLetter> councilLetters=new();

        private CouncilLetter WrapCouncilSpeech(CouncilSeat seat,float width)
        {
            int index=seat.number-1;
            while (councilLetters.Count<=index) councilLetters.Add(new CouncilLetter());
            return WrapHearthLetter(councilLetters[index],seat.spoken,width);
        }

        private static CouncilLetter WrapHearthLetter(CouncilLetter letter,string message,float width)
        {
            LoadLettering();
            if (letter.words==message && letter.limit==width) return letter;
            letter.lines.Clear();
            letter.words=message; letter.limit=width; letter.widest=0;
            int first=0;
            while(first<message.Length)
            {
                int stop=first, space=-1;
                float filled=0;
                while(stop<message.Length)
                {
                    float advance=lettering.widths[Glyph(message[stop])];
                    if (filled+advance>width && stop>first) break;
                    if (message[stop]==' ') space=stop;
                    filled+=advance;
                    stop++;
                }
                int cut=stop<message.Length && space>first ? space : stop;
                string line=message.Substring(first,cut-first).TrimEnd();
                letter.lines.Add(line);
                letter.widest=Mathf.Max(letter.widest,HudMeasure(line));
                first=cut;
                while(first<message.Length && message[first]==' ') first++;
            }
            return letter;
        }

        private readonly List<Rect> councilFaces=new();
        private Rect councilFlameBounds;

        private static float IntersectionArea(Rect a,Rect b)
        {
            float dx=Mathf.Min(a.xMax,b.xMax)-Mathf.Max(a.xMin,b.xMin);
            float dy=Mathf.Min(a.yMax,b.yMax)-Mathf.Max(a.yMin,b.yMin);
            return Mathf.Max(0,dx)*Mathf.Max(0,dy);
        }

        private Rect SpeechPosition(Vector2 head,float width,float height,float w,float bottom)
        {
            // Try the space at both shoulders and above the cap. Keeping the fire, faces and
            // other letters clear costs much more than using a slightly longer parchment tail.
            var best=new Rect(0,0,width,height);
            float bestCost=float.PositiveInfinity;
            float maxY=Mathf.Max(43,bottom-height);
            for(int row=-2;row<=2;row++)
                for(int column=-3;column<=3;column++)
                {
                    float x=Mathf.Clamp(head.x-width*.5f+column*(width*.52f+4),4,Mathf.Max(4,w-width-4));
                    float y=Mathf.Clamp(head.y-height-5+row*(height*.55f+3),43,maxY);
                    var trial=new Rect(Mathf.Round(x),Mathf.Round(y),width,height);
                    var end=new Vector2(Mathf.Clamp(head.x,trial.xMin,trial.xMax),Mathf.Clamp(head.y,trial.yMin,trial.yMax));
                    float cost=(end-head).sqrMagnitude + .05f*(trial.center-head).sqrMagnitude;
                    if (trial.center.y>head.y) cost+=45;
                    cost+=IntersectionArea(trial,councilFlameBounds)*90;
                    foreach(var face in councilFaces) cost+=IntersectionArea(trial,face)*90;
                    foreach(var other in councilBubbles) cost+=IntersectionArea(trial,other)*120;
                    if(cost>=bestCost) continue;
                    best=trial;
                    bestCost=cost;
                }
            return best;
        }

        private void ProtectFacesAndFire()
        {
            councilFaces.Clear();
            foreach(var seat in CouncilSeats)
            {
                if (!CouncilPortraitFigure(seat.person)) continue;
                CouncilHead(seat,out var head,out var feetAt);
                float tall=Mathf.Max(10,feetAt.y-head.y);
                councilFaces.Add(new Rect(head.x-tall*.37f-2,head.y-3,tall*.74f+4,tall*.85f+4));
            }
            var screen=CouncilScreenPoint(World(councilFireAt));
            float fireHeight=Screen.height*1.4f/(2*villageCamera.orthographicSize*HudScale);
            var basePoint=HudPoint(screen,HudScale);
            councilFlameBounds=new Rect(basePoint.x-fireHeight*.62f,basePoint.y-fireHeight,
                fireHeight*1.24f,fireHeight+6);
        }

        private static readonly Color32[] CouncilSeals={
            new(230,180,106,255), new(168,196,162,255), new(208,144,117,255), new(153,181,197,255),
            new(205,164,190,255), new(216,200,157,255), new(151,192,185,255)
        };
        private static void VoiceSeal(int number,float x,float y)
        {
            int variant=(number-1)%CouncilSeals.Length;
            var wax=CouncilSeals[variant];
            x=Mathf.Round(x); y=Mathf.Round(y);
            Bar(x-3,y-2,7,5,HudInk); Bar(x-2,y-3,5,7,HudInk);
            Bar(x-2,y-1,5,3,wax); Bar(x-1,y-2,3,5,wax);
            if ((variant&1)!=0) Bar(x,y-1,1,3,HudLeather);
            if ((variant&2)!=0) Bar(x-1,y,3,1,HudLeather);
            if ((variant&4)!=0) Bar(x-1,y-1,1,1,HudInk);
        }

        private static void DrawBarkTail(Rect bark,Vector2 head)
        {
            var start=new Vector2(Mathf.Clamp(head.x,bark.xMin+1,bark.xMax-1),Mathf.Clamp(head.y,bark.yMin+1,bark.yMax-1));
            // A thin, stepped fold points out of the nearest edge, even for a speaker behind the fire.
            float length=Vector2.Distance(start,head);
            // For a distant slip, its matching wax seal identifies the speaker.
            // A truncated leader could end at the neighbouring traveller instead.
            if (length>18) return;
            int steps=Mathf.CeilToInt(length);
            var direction=(head-start).normalized;
            for(int i=steps;i>=1;i--)
            {
                var p=Vector2Int.RoundToInt(start+direction*i);
                Bar(p.x-1,p.y-1,3,3,HudInk);
                Bar(p.x,p.y,1,1,HudGold);
            }
        }

        private void DrawCouncilSpeech(float w,float bottom,CouncilPhase stage,Vector2 pointer)
        {
            if (stage!=CouncilPhase.Discussion) return;
            councilBubbles.Clear();
            ProtectFacesAndFire();
            var hover=CouncilSeatAt(pointer);
            float time=Time.timeSinceLevelLoad;
            foreach(var seat in CouncilSeats)
            {
                if (!CouncilPortraitFigure(seat.person)) continue;
                CouncilHead(seat,out var head,out var foot);
                if (head.x<-10 || head.x>w+10 || head.y>bottom+15) continue;
                bool speaking=!string.IsNullOrEmpty(seat.spoken) && seat.speechUntil>time;
                if (!speaking)
                {
                    if (seat==hover)
                        Hover(seat.name+" · "+TradeNames[seat.trade],
                            stage==CouncilPhase.Discussion && seat!=CouncilLocalSeat ? "Щёлкните, чтобы назвать подозреваемого" : null);
                    continue;
                }
                LoadLettering();
                float lineWidth=Mathf.Min(w*.30f,137);
                var letter=WrapCouncilSpeech(seat,lineWidth);
                float width=Mathf.Max(HudMeasure(seat.name)+15,letter.widest);
                var p=SpeechPosition(head,width+12,19+letter.lines.Count*14,w,bottom);
                councilBubbles.Add(p);
                DrawBarkTail(p,head);
                Bar(p.x+2,p.y,p.width-4,p.height,HudInk);
                Bar(p.x,p.y+2,p.width,p.height-4,HudInk);
                Bar(p.x+1,p.y+2,p.width-2,p.height-4,FolioPaper);
                Bar(p.x+3,p.y+1,p.width-6,1,HudPaper);
                Bar(p.x+2,p.yMax-2,p.width-4,1,FolioRule);
                VoiceSeal(seat.number,p.x+8,p.y+8);
                VoiceSeal(seat.number,head.x,head.y-5);
                HudText(p.x+15,p.y+1,seat.name,FolioRust);
                for(int i=0;i<letter.lines.Count;i++) HudText(p.x+6,p.y+15+i*14,letter.lines[i],FolioInk);
            }
        }
    }
}
