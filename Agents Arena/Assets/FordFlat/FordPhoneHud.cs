using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // The native input sheet owns composition, editing and clipboard actions while visible.
        // Copy the result only on Done. Android's Back or a phase change discards the draft.
        private TouchScreenKeyboard phoneKeyboard;
        private bool phoneCouncil;

        private bool OpenPhoneKeyboard(string value,string label,int limit,bool code=false)
        {
            if (!MobileTouchActive || !TouchScreenKeyboard.isSupported) return false;
            ClosePhoneKeyboard();
            TouchScreenKeyboard.hideInput=false;
            phoneKeyboard=TouchScreenKeyboard.Open(value,code?TouchScreenKeyboardType.ASCIICapable:TouchScreenKeyboardType.Default,
                false,false,false,false,label,limit);
            return phoneKeyboard!=null;
        }

        private void ClosePhoneKeyboard()
        {
            if (phoneKeyboard!=null) phoneKeyboard.active=false;
            phoneKeyboard=null;
            phoneCouncil=false;
        }

        private bool PollPhoneKeyboard(bool council)
        {
            if (phoneKeyboard==null || council!=phoneCouncil) return false;
            var status=phoneKeyboard.status;
            if (status==TouchScreenKeyboard.Status.Visible) return true;
            string result=status==TouchScreenKeyboard.Status.Done ? phoneKeyboard.text : null;
            ClosePhoneKeyboard();
            if (council)
            {
                councilTextKeyFrame=Time.frameCount;
                if (result!=null)
                {
                    councilDraft=PhoneSpeechText(result, MeetingLetters);
                    SendCouncilDraft();
                }
                else CloseCouncilDraft();
            }
            else
            {
                if (result!=null) ApplyPhoneLobbyText(result);
                EditLobbyField(LobbyField.None);
            }
            return true;
        }

        private void ApplyPhoneLobbyText(string text)
        {
            SetLobbyValue("");
            foreach (var letter in text) TypeLobbyCharacter(letter);
        }

        private static string PhoneSpeechText(string text, int limit)
        {
            LoadLettering();
            var result=new System.Text.StringBuilder(limit);
            foreach (char letter in text)
            {
                if (!char.IsControl(letter) && letter!='<' && letter!='>' && glyphs.ContainsKey(letter)) result.Append(letter);
                if (result.Length==limit) break;
            }
            return result.ToString();
        }

        // Use identical rectangles for drawing and hit testing, including both lobby columns.
        private readonly struct LobbyLayout
        {
            private readonly Rect p;
            private float ColWidth => Mathf.Floor((p.width-36)/2);
            private float Left => p.x+12;
            private float Right => p.xMax-12-ColWidth;
            private readonly bool guestOnly;
            public LobbyLayout(Rect page,bool guestOnly=false) { p=page; this.guestOnly=guestOnly; }

            private Rect Form(float y,float x,float width) => new(Left+x,p.y+y,width,34);
            private Rect List(float y,float x,float width) => new(Right+x,p.y+y,width,34);
            private Rect Slice(float y,float offset,float trim) => LobbyCol(LobbyRow(p,y),offset,p.width-24-trim);

            public Rect Name => MobileTouchActive ? Form(64,0,ColWidth) : Slice(35,62,62);
            public Rect Room => MobileTouchActive ? Form(122,0,ColWidth) : Slice(62,62,62);
            public Rect Code => MobileTouchActive ? Form(guestOnly?122:218,0,ColWidth-85) : Slice(116,62,176);
            public Rect Seats => MobileTouchActive ? Form(160,0,72) : LobbyCol(LobbyRow(p,89),0,70);
            public Rect InitialAgents => MobileTouchActive ? Form(160,76,82) : LobbyCol(LobbyRow(p,89),76,84);
            public Rect Create => MobileTouchActive ? Form(160,162,ColWidth-162) : LobbyCol(LobbyRow(p,89),p.width-144,120);
            public Rect Join => MobileTouchActive ? Form(guestOnly?122:218,ColWidth-81,81) : LobbyCol(LobbyRow(p,116),p.width-130,106);
            public Rect Header => MobileTouchActive ? List(45,0,ColWidth) : LobbyRow(p,147);
            public Rect Refresh => MobileTouchActive ? List(45,ColWidth-82,82) : LobbyCol(Header,Header.width-79,79);
            public Rect RoomAt(int i) => MobileTouchActive ? List(83+i*36,0,ColWidth) : LobbyRow(p,173+i*24);
            public Rect Next => MobileTouchActive ? List(229,0,ColWidth) : LobbyRow(p,p.height-49);
#if UNITY_ANDROID
            public Rect Download => new(p.xMax-167,p.y+5,118,35);
#endif
            public Rect Close => MobileTouchActive ? new Rect(p.xMax-43,p.y+5,36,35) : new Rect(p.xMax-30,p.y+6,23,20);
            public Rect Invite => MobileTouchActive ? Form(57,0,ColWidth) : LobbyRow(p,55);
            public Rect AgentAdd => MobileTouchActive ? Form(164,0,ColWidth) : Slice(p.height-132,0,(p.width-20)*.5f);
            public Rect AgentRemove => MobileTouchActive ? List(164,0,ColWidth) : Slice(p.height-132,(p.width-20)*.5f,(p.width-20)*.5f);
            public Rect Start => MobileTouchActive ? Form(p.height-75,0,ColWidth) : LobbyRow(p,p.height-78);
            public Rect Leave => MobileTouchActive ? List(p.height-75,0,ColWidth) : LobbyRow(p,p.height-50);
            public int Count => MobileTouchActive ? 4 : Mathf.Clamp(Mathf.FloorToInt((p.height-223)/24),1,4);

            public Vector2 Label(LobbyField field)
            {
                if (!MobileTouchActive) return LobbyRow(p,field==LobbyField.Name?35:field==LobbyField.Room?62:116).position+Vector2.up*2;
                return new Vector2(Left,p.y+(field==LobbyField.Name?46:field==LobbyField.Room || guestOnly?104:200));
            }
        }

        private void DrawLobbyTab()
        {
            var tab=LobbyTab();
            HudPanel(tab);
            if (MobileTouchActive) HudCenter(tab.center.x,tab.center.y-8,"Лобби",HudPaper);
            else { HudText(tab.x+4,tab.y+2,"Лобби",HudPaper); KeyCap(tab.xMax-12,tab.y+4,"F4"); }
        }
    }
}
