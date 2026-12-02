using UnityEngine;
using UnityEngine.InputSystem;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private Texture2D workInstruments, workbenches;
        
        private const int BoardWidth=466, BoardHeight=198;
        private static Rect WorkHelpButton => MobileTouchActive ? new Rect(380,5,36,36) : new Rect(386,11,32,25);
        private static Rect WorkCloseButton => MobileTouchActive ? new Rect(424,5,36,36) : new Rect(430,11,26,25);
        private static float WorkAreaHeight(float height) => MobileTouchActive ? height-52 : height;
        private static readonly Color32 WorkPlank = new(109,77,62,255), WorkHoney = new(183,132,80,255),
            WorkBronze = new(143,106,74,255), WorkRiver = new(96,131,132,255), WorkCarve = new(65,49,52,255);
        private static readonly int[] ToolCells = { 0,1,2,5,6,7 };

        private float WorkPanelScale(float width,float height) =>
            Mathf.Min(1,Mathf.Min((width-12)/BoardWidth,(WorkAreaHeight(height)-12)/(BoardHeight+(work.workHelp && !MobileTouchActive ? 35 : 0))));

        private int WorkPanelButton()
        {
            float width=HudSurface.width/HudScale, height=HudSurface.height/HudScale, scale=WorkPanelScale(width,height);
            var p=HudPoint(Mouse.current.position.ReadValue(),HudScale);
            p=(p-new Vector2(Mathf.Round((width-BoardWidth*scale)/2),Mathf.Round((WorkAreaHeight(height)-(BoardHeight+(work.workHelp && !MobileTouchActive?35:0))*scale)/2)))/scale;
            return WorkCloseButton.Contains(p) ? 2 : WorkHelpButton.Contains(p) ? 1 : 0;
        }

        private Texture2D WorkshopTexture(string name)
        {
            string variant=QualitySettings.activeColorSpace==ColorSpace.Linear ? "Linear" : "";
            return Resources.Load<Texture2D>("FordFlat/Hearth/"+name+variant);
        }

        private void DrawCraftGame(float width, float height)
        {
            if (work.bench == null) return;
            if (!workInstruments) { workInstruments=WorkshopTexture("Workshop"); workbenches=WorkshopTexture("Workbenches"); }
            int h=BoardHeight+(work.workHelp && !MobileTouchActive ? 35 : 0);
            var oldMatrix=GUI.matrix;
            float scale=WorkPanelScale(width,height);
            GUI.matrix=oldMatrix * Matrix4x4.TRS(new Vector3(Mathf.Round((width-BoardWidth*scale)/2),
                Mathf.Round((WorkAreaHeight(height)-h*scale)/2),0),Quaternion.identity,new Vector3(scale,scale,1));
            HudPanel(new Rect(0,0,BoardWidth,h));
            WorkInk(ToolCells[work.bench.trade],12,6,1,Color.white);
            HudText(49,16,WorkTitles[work.bench.trade],HudPaper);
            DrawYield();
            if (MobileTouchActive)
            {
                LobbyButton(WorkHelpButton,"?"); LobbyButton(WorkCloseButton,"×");
            }
            else { WorkKey(WorkHelpButton.x,14,"?"); WorkKey(WorkCloseButton.x,14,"Esc"); }
            GUI.BeginGroup(new Rect(13,43,440,112));
            GUI.DrawTextureWithTexCoords(new Rect(0,0,440,112),workbenches,new Rect(0,(5-work.bench.trade)/6f,1,1/6f),true);
            switch (work.bench.trade)
            {
                case 0: DrawOilMeasure(); break;
                case 1: DrawLoaves(); break;
                case 2: DrawApothecary(); break;
                case 3: DrawSluice(); break;
                case 4: DrawBellRopes(); break;
                case 5: DrawTenons(); break;
            }
            if (!string.IsNullOrEmpty(work.workHint))
            {
                float hw=HudMeasure(work.workHint)+12;
                HudFill(new Rect(435-hw,94,hw,15),HudInk);
                HudText(440-hw,94,work.workHint,HudGold,12);
            }
            GUI.EndGroup();
            if (MobileTouchActive)
                HudText(17,167,work.workHelp ? WorkBenefit() : Instructions[work.bench.trade],HudPaper);
            else DrawWorkKeys();
            if (work.workHelp && !MobileTouchActive)
            {
                HudFill(new Rect(14,190,BoardWidth-28,1),WorkPlank);
                HudText(16,194,Instructions[work.bench.trade],HudPaper);
                HudText(16,212,WorkBenefit(),HudMuted,12);
            }
            GUI.matrix=oldMatrix;
        }

        private void DrawYield()
        {
            var item=work.bench.trade switch { 0=>FordItem.Oil,1=>FordItem.Bread,2=>FordItem.Bandage,
                3=>FordItem.Flour,4=>FordItem.WispSalt, _=>work.timberBow ? FordItem.Crossbow : FordItem.Snare };
            HudIcon(322,11,item);
            if (work.bench.trade==2) HudIcon(347,11,FordItem.WispSalt);
            else if (work.bench.trade==5 && work.timberBow) HudIcon(347,11,FordItem.Bolt);
        }

        private static float WorkKey(float x,float y,string key)
        {
            float w=Mathf.Max(18,HudMeasure(key)+8);
            HudFill(new Rect(x,y,w,17),WorkPlank);
            HudFill(new Rect(x+1,y,w-2,14),WorkCarve);
            HudText(x+(w-HudMeasure(key))/2,y,key,HudPaper,12);
            return x+w;
        }

        private static float KeyAction(float x,string key,string action)
        {
            float end=WorkKey(x,167,key)+6;
            HudText(end,167,action,HudMuted); return end+HudMeasure(action)+14;
        }
        private void DrawWorkKeys()
        {
            float x=17;
            switch(work.bench.trade)
            {
                case 0: KeyAction(x,"Пробел","держать кран"); break;
                case 1: x=KeyAction(x,"WASD","надрез"); KeyAction(x,"Backspace","назад"); break;
                case 2: x=KeyAction(x,"A D","сбор"); x=KeyAction(x,"Пробел","в ступку"); KeyAction(x,"Backspace","убрать"); break;
                case 3: KeyAction(x,"A D","затвор"); break;
                case 4: x=KeyAction(x,"A S D","звон"); KeyAction(x,"Пробел","послушать"); break;
                case 5: x=KeyAction(x,"A D","сдвиг"); x=KeyAction(x,"Пробел","посадить"); KeyAction(x,"Q E","заказ"); break;
            }
        }

        private string WorkBenefit() => work.bench.trade switch
        {
            0 => "Ближайший потухший дозорный факел получит масло.",
            1 => work.bench.flour>0 || ItemCount(FordItem.Flour)>0 ? "Мука в запасе. Печь даст три каравая." : "Один каравай себе, второй жителю у печи.",
            2 => "Соль проявит следы. Перевязь поможет раненому.",
            3 => "Часть помола отправится в деревенскую пекарню.",
            4 => "Звон на время отметит на компасе раненого или руну.",
            _ => !bridgeMended ? "Первая вязка вернёт настил северному мосту." :
                work.timberBow ? "За работу выдадут арбалет с болтами." : "За работу выдадут силки."
        };

        private void WorkInk(int cell,float x,float y,int scale,Color tint)
        {
            var old=GUI.color;
            GUI.color=HudPigment(tint);
            GUI.DrawTextureWithTexCoords(new Rect(x,y,32*scale,32*scale),workInstruments,
                new Rect((cell%4)*.25f,(3-cell/4)*.25f,.25f,.25f),true);
            GUI.color=old;
        }
        private static void WorkBar(float x,float y,float width,float value,Color color)
        {
            HudFill(new Rect(x,y,width,6),WorkCarve);
            HudFill(new Rect(x,y,width,1),WorkPlank);
            HudFill(new Rect(x,y+2,Mathf.Floor(width*Mathf.Clamp01(value)),3),color);
        }

        private void DrawOilMeasure()
        {
            WorkInk(0,42,-2,2,Color.white);
            int bottom=91, height=49, x=78, mark=bottom-Mathf.RoundToInt(work.oilMark*height);
            HudFill(new Rect(x-4,37,41,2),HudMuted);
            HudFill(new Rect(x-2,39,2,52),WorkBronze);
            HudFill(new Rect(x+32,39,2,52),WorkBronze);
            HudFill(new Rect(x,90,32,3),WorkBronze);
            int fill = Mathf.RoundToInt(height*work.measure);
            HudFill(new Rect(x,bottom-fill,32,fill),WorkHoney);
            if (fill>0) HudFill(new Rect(x,bottom-fill,32,2),HudGold);
            if (work.pouring)
            {
                int fall = (int)(work.workAge*45)%8;
                for (int y=39+fall;y<bottom-fill;y+=8) HudFill(new Rect(x+16,y,2,4),HudGold);
            }
            HudFill(new Rect(x+26,mark,18,2),HudGold);
            HudFill(new Rect(x+36,mark-2,6,6),HudGold);
            for(int i=0;i<2;i++)
            {
                int lx=216+i*72;
                WorkInk(8,lx,17,2,i==work.stage ? Color.white : new Color(.78f,.75f,.69f));
                if(i<work.stage)
                {
                    int h=6+(int)(work.workAge*4)%3;
                    HudFill(new Rect(lx+28,54-h,6,h),WorkHoney);
                    HudFill(new Rect(lx+30,53-h/2,2,h/2),HudPaper);
                }
                if(i==work.stage) HudFill(new Rect(lx+16,83,32,2),HudGold);
            }
        }

        private void DrawLoaves()
        {
            for (int sample=0; sample<2; sample++)
            {
                int x=sample==0 ? 41 : 244;
                WorkInk(sample==0 ? 14 : 1,x,3,3,Color.white);
                int[] trail = sample==0 ? work.pattern : work.cut;
                int n = sample==0 ? work.cutLength : work.cutCount;
                int gx=x+35,gy=35,step=13;
                for (int i=0;i<9;i++) HudFill(new Rect(gx+i%3*step,gy+i/3*step,2,2),WorkPlank);
                for (int i=1;i<n;i++)
                {
                    int a=trail[i-1],b=trail[i],ax=gx+a%3*step,bx=gx+b%3*step,ay=gy+a/3*step,by=gy+b/3*step;
                    HudFill(new Rect(Mathf.Min(ax,bx),Mathf.Min(ay,by),Mathf.Abs(ax-bx)+2,Mathf.Abs(ay-by)+2),WorkCarve);
                }
                int start=trail[0], end=trail[n-1];
                HudFill(new Rect(gx+start%3*step-2,gy+start/3*step-2,6,6),HudPaper);
                HudFill(new Rect(gx+end%3*step-1,gy+end/3*step-1,4,4),sample==0 ? HudGold : HudJade);
                if(sample==1) WorkInk(9,gx+end%3*step-2,gy+end/3*step-23,1,Color.white);
            }
        }

        private void DrawApothecary()
        {
            for (int i=0;i<3;i++)
            {
                int x=8+i*95;
                if (i==work.choice)
                {
                    HudFill(new Rect(x,2,88,1),WorkBronze);
                    HudFill(new Rect(x,2,1,68),WorkBronze);
                    HudFill(new Rect(x+87,2,1,68),WorkBronze);
                    HudFill(new Rect(x,69,88,2),HudGold);
                }
                WorkInk(2+i,x+10,5,2,Color.white);
                HudText(x+13,73,HerbNames[i],i==work.choice ? HudPaper : HudMuted,12);
                for (int j=0;j<Mathf.Max(work.herbWanted[i],work.herbIn[i]);j++)
                {
                    bool needed=j<work.herbWanted[i], done=j<work.herbIn[i];
                    int px=x+20+j*9;
                    HudFill(new Rect(px,91,6,5),needed ? WorkBronze : WorkCarve);
                    if (done) HudFill(new Rect(px+1,92,4,3),needed ? HudJade : WorkHoney);
                }
            }
            WorkInk(10,309,12,3,Color.white);
            int sum=work.herbIn[0]+work.herbIn[1]+work.herbIn[2],wanted=work.herbWanted[0]+work.herbWanted[1]+work.herbWanted[2];
            WorkBar(333,95,48,(float)sum/wanted,HudJade);
        }

        private void DrawSluice()
        {
            WorkInk(5,13,8,3,Color.white);
            int start=129,wide=247;
            WorkInk(11,start-13,0,1,Color.white);
            HudFill(new Rect(start,31,wide,12),WorkCarve);
            HudFill(new Rect(start,40,wide,3),WorkRiver);
            for (int i=1;i<12;i++) HudFill(new Rect(start+i*wide/12,32,1,6),WorkPlank);
            int band=Mathf.RoundToInt(start+wide*(MillStream-MillBandHalf));
            int bandWidth=Mathf.RoundToInt(wide*2*MillBandHalf);
            HudFill(new Rect(band,33,bandWidth,6),WorkRiver);
            HudFill(new Rect(band,31,2,10),HudJade);
            HudFill(new Rect(band+bandWidth-2,31,2,10),HudJade);
            int gate=start+Mathf.RoundToInt(work.millGate*wide);
            HudFill(new Rect(gate-3,25,7,24),WorkBronze);
            HudFill(new Rect(gate-1,24,3,22),HudPaper);
            HudIcon(start-4,57,FordItem.Flour);
            bool milling = MillInBand;
            WorkBar(start+26,69,wide-26,work.grist,milling ? HudGold : WorkBronze);
            if (work.grist<=0) return;
            // A few grains spill from the retreating fill only while the gate is losing its purchase.
            int tip = start+26+Mathf.RoundToInt((wide-26)*work.grist);
            for (int i=0;i<3;i++)
            {
                int fall = (work.millTick/8+i*4)%12;
                int x = milling ? start+11+(i%2)*3 : tip-fall/3;
                int y = milling ? 49+fall : 73+fall;
                HudFill(new Rect(x,y,2,2),i==1 ? WorkHoney : HudPaper);
            }
        }

        private void DrawBellRopes()
        {
            bool listening=work.workAge-work.replayFrom<work.cutLength*.58f+.2f;
            for (int i=0;i<3;i++)
            {
                bool lit=listening ? ListeningNote>=0 && work.pattern[ListeningNote]==i : work.workAge-work.struckAt<.24f && work.lastBell==i;
                int x=29+i*91;
                HudFill(new Rect(x+33,0,2,10),WorkBronze);
                WorkInk(6,x,lit ? 10 : 6,2,lit ? new Color(1,.99f,.82f) : new Color(.76f,.73f,.72f));
                WorkKey(x+21,81,MobileTouchActive ? (i+1).ToString() : i==0 ? "A" : i==1 ? "S" : "D");
                if (lit) { HudFill(new Rect(x+5,38,3,13),HudGold); HudFill(new Rect(x+57,38,3,13),HudGold); }
            }
            WorkInk(12,306,0,3,Color.white);
            HudText(323,84,listening ? "Слушай…" : "Повтори",listening ? HudMuted : HudGold);
            for (int i=0;i<work.cutLength;i++)
            {
                HudFill(new Rect(325+i*14,49,8,6),WorkPlank);
                if (i<work.stage) HudFill(new Rect(326+i*14,50,6,4),HudJade);
            }
        }

        private void DrawTenons()
        {
            int x=143;
            WorkInk(7,33,9,2,Color.white);
            WorkInk(13,52,52,1,Color.white);
            HudFill(new Rect(x,10,144,9),WorkPlank);
            for (int i=0;i<4;i++)
            {
                int top=work.mortise[(i+work.choice)%4]*6;
                int seat=work.mortise[(i+work.pattern[work.stage])%4]*6;
                int rx=x+36*i;
                HudFill(new Rect(rx,19,33,top),WorkHoney);
                HudFill(new Rect(rx+4,19,2,top-1),WorkBronze);
                HudFill(new Rect(rx,56+seat,33,88-(56+seat)),WorkPlank);
                HudFill(new Rect(rx,56+seat,33,2),HudGold);
                HudFill(new Rect(rx+33,57,3,31),WorkPlank);
            }
            HudFill(new Rect(x,88,144,4),WorkBronze);
            HudIcon(334,19,work.timberBow ? FordItem.Crossbow : FordItem.Snare,2);
            for(int i=0;i<2;i++)
            {
                HudFill(new Rect(337+i*22,73,13,6),WorkBronze);
                if (i<work.stage) HudFill(new Rect(338+i*22,74,11,3),HudJade);
            }
        }
    }
}
