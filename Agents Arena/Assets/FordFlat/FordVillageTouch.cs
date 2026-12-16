using System;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
#if UNITY_ANDROID || UNITY_EDITOR
        private FordTouchInput mobileTouch;
        private static bool MobileTouchActive { get; set; }
        private Action cancelTouchDrag;
        private void EnableMobileTouch()
        {
            if(mobileTouch!=null) return;
            mobileTouch=new FordTouchInput();
            cancelTouchDrag=ForgetHudPress;
            MobileTouchActive=true;
        }
        private void DisableMobileTouch()
        {
            if(mobileTouch==null) return;
            mobileTouch.Dispose(); mobileTouch=null; MobileTouchActive=false;
        }
        private const int TouchWorld=0, TouchMenu=1, TouchBench=2;
        private int TouchMode => OnlineMenuOpen || WaitingForOnlineWorld(FordNetSession.Active) || hudHelp || hudChart || CouncilActive || MarketOpen || voicePage
            ? TouchMenu : CraftOpen ? TouchBench+work.bench.trade : TouchWorld;
        private int laidOutMode;
        private void PollMobileControls()
        {
            var safe=HudSurface;
            float scale=HudScale, width=safe.width/scale, height=safe.height/scale;
            laidOutMode=TouchMode;
            bool canWalk=laidOutMode==TouchWorld && !WatchFinished && ResidentCanAct(localResident);
            // Leave the pockets and rune seals to their own input even on narrow displays.
            float walkWidth=Mathf.Max(62,Mathf.Min(143,BeltBounds(width,height).xMin-66));
            var walkArea=new Rect(0,Mathf.Max(0,height-157),walkWidth,Mathf.Min(height,157));
            mobileTouch.Layout(laidOutMode,canWalk,new Vector2(Mathf.Min(55,walkWidth/2),height-58),walkArea);
            if(laidOutMode==TouchWorld) LayoutWorldButtons(width,height);
            else if(laidOutMode>=TouchBench) LayoutWorkButtons(width,height,work.bench.trade);
            mobileTouch.Poll(safe,scale,cancelTouchDrag);
        }
        private static Rect WorldActionCell(float w,float h,int index)
            => new(w-65-index%2*61,h-49-index/2*46,57,42);

        private static Rect WorldTurnCell(float w,float h,bool right)
        {
            // Reserve both action rows even when only one action is available. The right thumb
            // can return to the same camera targets while walking between different work sites.
            var upperAction=WorldActionCell(w,h,right?2:3);
            return new Rect(upperAction.x+3,upperAction.y-49,51,42);
        }
        private void LayoutWorldButtons(float w,float h)
        {
            mobileTouch.Add(WorldTurnCell(w,h,false),Key.Q,"turnLeft");
            mobileTouch.Add(WorldTurnCell(w,h,true),Key.E,"turnRight");
            if(!WatchFinished && !WatchRunning && !wolfForm && !ChangingShape)
                mobileTouch.Add(new Rect(5,4,50,44),Key.Tab); // Existing profession portrait.
            int count=WatchFinished ? 0 : CollectVillageActions();
            bool canRestart=!NetGuest || net.LocalPeer==net.OwnerPeer && net.Peers.Length>=2;
            if((!WatchRunning || WatchSpectating && !NetGuest) && canRestart)
                hearthActions[count++]=new HearthAction("F3","Book","Дозор");
            if(!WatchFinished && (!NetGuest || WatchSpectating) && !ChangingShape)
                hearthActions[count++]=new HearthAction("F2","Focus",WatchSpectating?"Обзор":secondTraveller!=null?"Смена":"Вдвоём");

            const int perPage=3;
            bool pages=count>4;
            mobileTouch.LimitPage(pages?(count+perPage-1)/perPage:1);
            int first=pages?mobileTouch.Page*perPage:0;
            int shown=Mathf.Min(count-first,pages?perPage:4);
            for(int i=0;i<shown;i++)
            {
                var a=hearthActions[first+i];
                var key=a.key switch {
                    "Z"=>Key.Z,"G"=>Key.G,"X"=>Key.X,"V"=>Key.V,"C"=>Key.C,"F"=>Key.F,
                    "T"=>Key.T,"M"=>Key.M,"Enter"=>Key.Enter,"F5"=>Key.F5,"Space"=>Key.Space,"R"=>Key.R,"F3"=>Key.F3,"F2"=>Key.F2,
                    _=>throw new ArgumentOutOfRangeException(nameof(a.key),a.key,null) };
                var name=key switch {
                    Key.Z=>"Взять", Key.G=>"Дело", Key.X=>VampireForm ? "Взлёт" : ItemAt(ActiveSlot) switch {
                        FordItem.Crossbow=>"Выстрел",FordItem.WispSalt=>"Метка",FordItem.Bandage=>"Лечить",
                        FordItem.Bread=>"Съесть",FordItem.Snare=>"Силок",FordItem.Oil=>"Масло",FordItem.Flour=>"Мука",FordItem.SunPowder=>"Ослепить",FordItem.AshSeal=>"Печать",FordItem.MirrorCharm=>"Проверить",_=>"Предмет" }, Key.V=>"Цель",
                    Key.M=>"Работа", Key.Enter=>"Лавка", Key.F5=>"Осмотр", Key.C=>"Созвать", Key.F=>nearestTorch.lit?"Гасить":"Зажечь",
                    Key.T=>"Облик", Key.Space=>a.art=="Rune"?"Руна":"Удар", Key.R=>Owner(localResident).patrolBleeding ? "Повязка" : "Спасти", _=>a.title
                };
                mobileTouch.Add(WorldActionCell(w,h,i),key,a.art,name);
            }
            if(pages) mobileTouch.Add(WorldActionCell(w,h,3),Key.None,"more","Ещё");
        }
        private readonly struct WorkTouch
        {
            internal readonly Key key;
            internal readonly string glyph,label;
            internal WorkTouch(Key key,string glyph,string label)
            { this.key=key; this.glyph=glyph; this.label=label; }
        }
        private static readonly WorkTouch[][] BenchControls = {
            new[]{new WorkTouch(Key.Space,"Oil","Лить")},
            new[]{new WorkTouch(Key.A,"left",""),new(Key.W,"up",""),new(Key.S,"down",""),new(Key.D,"right",""),new(Key.Backspace,"undo","Отмена")},
            new[]{new WorkTouch(Key.A,"left",""),new(Key.D,"right",""),new(Key.Space,"WispSalt","В ступку"),new(Key.Backspace,"undo","Убрать")},
            new[]{new WorkTouch(Key.A,"left","Тянуть"),new(Key.D,"right","Тянуть")},
            new[]{new WorkTouch(Key.A,"CouncilBell","Левый"),new(Key.S,"CouncilBell","Средний"),new(Key.D,"CouncilBell","Правый"),new(Key.Space,"listen","Слушать")},
            new[]{new WorkTouch(Key.A,"left",""),new(Key.D,"right",""),new(Key.Space,"Hand","Вставить"),new(Key.Q,"turnRight","Заказ")}
        };
        private void LayoutWorkButtons(float w,float h,int trade)
        {
            var controls=BenchControls[trade];
            float left=Mathf.Round((w-controls.Length*78+6)/2);
            for(int i=0;i<controls.Length;i++)
            {
                var a=controls[i];
                mobileTouch.Add(new Rect(left+78*i,h-46,72,42),a.key,a.glyph,a.label);
            }
        }
        private void DrawMobileControls()
        {
            if(laidOutMode!=TouchMode) return; // The preceding tap may have opened a different HUD.
            if(mobileTouch.StickVisible) DrawThumbStick(mobileTouch.StickOrigin,mobileTouch.Stick);
            LoadFittings();
            for(int i=0;i<mobileTouch.ButtonCount;i++)
            {
                var b=mobileTouch.GetButton(i);
                if(b.glyph==null) continue; // Portrait already drawn by DrawDuty.
                var rect=b.area;
                bool down=mobileTouch.Down(b.key);
                bool compass=laidOutMode==TouchWorld && (b.glyph=="turnLeft" || b.glyph=="turnRight");
                int inkY=down?61:3;
                var source=laidOutMode>=TouchBench ? new Rect(down?76:1,86,72,42) :
                    compass ? new Rect(184,inkY,42,26) : new Rect(125,inkY,57,42);
                var painted=rect;
                if(compass) painted=new Rect(Mathf.Round(rect.center.x)-21,Mathf.Round(rect.center.y)-13,42,26);
                DrawTouchFitting(painted,source);
                float x=Mathf.Round(rect.center.x), y=Mathf.Round(rect.y+(string.IsNullOrEmpty(b.label)?rect.height/2:13)+(down?1:0));
                DrawTouchStamp(b.glyph,x,y,down?HudGold:HudPaper);
                if(!string.IsNullOrEmpty(b.label)) HudCenter(x,rect.yMax-16+(down?1:0),b.label,down?HudGold:HudPaper);
            }
        }
        private static void DrawTouchStamp(string art,float x,float y,Color color)
        {
            if(art=="turnLeft" || art=="turnRight")
            {
                int d=art=="turnRight"?1:-1;
                Bar(x-6,y-4,13,2,color);
                Bar(x-8*d-1,y-2,2,7,HudRim);
                for(int i=0;i<4;i++) Bar(x+(5+i)*d-1,y-7+i,2,9-i*2,color);
            }
            else if(art=="left" || art=="right" || art=="up" || art=="down")
            {
                bool horizontal=art=="left" || art=="right"; int d=art=="left" || art=="up"?-1:1;
                if(horizontal) Bar(x-6,y-1,13,3,color); else Bar(x-1,y-6,3,13,color);
                for(int i=0;i<5;i++)
                    if(horizontal) Bar(x+(3+i)*d-1,y-5+i,2,11-i*2,color);
                    else Bar(x-5+i,y+(3+i)*d-1,11-i*2,2,color);
            }
            else if(art=="undo") DrawTouchStamp("turnLeft",x,y,color);
            else if(art=="listen" || art=="CouncilBell") DrawCouncilStamp(1,x-10,y-10);
            else if(art=="BatFlight") DrawBatStamp(x,y,color);
            else if(art=="more") for(int i=-1;i<=1;i++) Diamond(x+i*9,y,color);
            else if(art.StartsWith("Face",StringComparison.Ordinal) && fittings.TryGetValue(art,out var face))
            {
                float aw=fittingsInk.width,ah=fittingsInk.height;
                GUI.DrawTextureWithTexCoords(new Rect(x-10,y-10,21,21),fittingsInk,new Rect((face.x+27)/aw,1-(face.y+37)/ah,21/aw,21/ah));
            }
            else if(fittings.TryGetValue(art,out var cut))
            {
                float scale=Mathf.Min(1,20f/Mathf.Max(cut.w,cut.h));
                float iw=Mathf.Round(cut.w*scale),ih=Mathf.Round(cut.h*scale);
                GUI.DrawTextureWithTexCoords(new Rect(Mathf.Round(x-iw/2),Mathf.Round(y-ih/2),iw,ih),fittingsInk,
                    new Rect((float)cut.x/fittingsInk.width,1-(float)(cut.y+cut.h)/fittingsInk.height,(float)cut.w/fittingsInk.width,(float)cut.h/fittingsInk.height));
            }
            else DrawMarketHearthArt(art,x-9,y-9);
        }
        private static Texture2D thumbstickInk;
        private static void DrawTouchFitting(Rect destination,Rect source)
        {
            if(!thumbstickInk)
                thumbstickInk=Resources.Load<Texture2D>(HearthArt+(QualitySettings.activeColorSpace==ColorSpace.Linear?"ThumbstickLinear":"Thumbstick"));
            GUI.DrawTextureWithTexCoords(destination,thumbstickInk,new Rect(source.x/256,1-source.yMax/128,source.width/256,source.height/128));
        }
        private static void DrawThumbStick(Vector2 origin,Vector2 input)
        {
            var baseRect=new Rect(Mathf.Round(origin.x)-41,Mathf.Round(origin.y)-41,84,84);
            DrawTouchFitting(baseRect,new Rect(0,0,84,84));
            Vector2 cap=origin+input*23;
            var capRect=new Rect(Mathf.Round(cap.x)-15,Mathf.Round(cap.y)-15,32,35);
            DrawTouchFitting(capRect,new Rect(88,3,32,35));
        }
#else
        private static bool MobileTouchActive => false;
#endif
    }
}
