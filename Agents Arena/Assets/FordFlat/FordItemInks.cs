using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        Sprite waxSeal, bootPrint, bootHeel, pawPrint, pawPad, trapSet, trapClosing, trapShut, chalkDust, flightBolt;
        readonly List<Sprite> hearthInks = new();
        readonly List<Texture2D> hearthSheets = new();

        void PrepareItemInks()
        {
            // One source pixel is one village pixel. The green-gold ink is the same dye used on the rune cairns.
            waxSeal=CutInk("Латунная скоба", new[] {
                "....s....","...sws...","..sw.ws..",".sw...ws.","sw.....ws",
                ".sw...ws.","..sw.ws..","...sws...","....s...." });
            bootPrint=CutInk("След сапога",new[] {".tt.","tllt","tltt",".tt.","....",".tt.",".lt."});
            bootHeel=CutInk("Пятка",new[] {"....","....","....","....","....",".tt.",".lt."});
            pawPad=CutInk("Подушечка лапы",new[] {".....",".....",".....",".....",".tlt.",".tlt.","..t.."});
            pawPrint=CutInk("Волчий след",new[] {".t.t.","lt.lt",".....","tlt.t",".tllt",".tlt.","..t.."});
            trapSet=CutInk("Петля расставлена",new[]{
                ".......ddddd.....",".....ddwwwwsdd...","...ddss.....wsd..","..ds.........ds..",
                ".ds..........sd..","..dw........sd...","...dww....dsd....",".....swwwwsd.....",
                "....sdsddsd......","..wss.....ssw....",".swd.......dbsd..","..d.........ddd.." });
            trapClosing=CutInk("Петля затягивается",new[]{
                "....s.......s....","....ds.....ss....",".....wd...sd.....","....ddwwwwwsd....",
                "....ds....ss.....","....sws..wds.....",".....wswssd......",".....dwwsd.......",
                "...sssd.dssw.....","..dsd.....ssd...."});
            trapShut=CutInk("Петля стянулась",new[]{
                "..s...........s..","..ds.........sd..","...wds.....sdw...","....dswd.wssd....",
                ".....sdwwwds.....","......sddds......",".....swd.dws.....","...wsd.....dsw...",
                "..sdd.......dds.." });
            chalkDust=CutInk("Мучная россыпь",new[]{
                "........w.......t....","...t..........w......",".......sww.......w...",
                "..w..ws.....ws.......","........w...ww...sws.","t.....ww..w.......w..",
                "...wt...........w....","..........ww......t..","...w.........t.......",".......t............." });
            flightBolt=CutInk("Тупой болт в полёте",new[]{".w.........",".sw......ds","..wssssswwl",".sd......ds",".s........."});
        }

        Sprite CutInk(string title,string[] rows)
        {
            int width=0;
            foreach (string row in rows) width=Mathf.Max(width,row.Length);
            var tex=new Texture2D(width,rows.Length,TextureFormat.RGBA32,false)
                { name=title, filterMode=FilterMode.Point, wrapMode=TextureWrapMode.Clamp, hideFlags=HideFlags.DontSave };
            var pixels=new Color32[width*rows.Length];
            for (int y=0;y<rows.Length;y++)
                for(int x=0;x<rows[y].Length;x++)
                    pixels[(rows.Length-y-1)*width+x]=rows[y][x] switch {
                        'd'=>new Color32(50,40,45,255),'s'=>new Color32(113,85,66,255),
                        'w'=>new Color32(211,175,113,255),'l'=>new Color32(224,240,185,255),
                        't'=>new Color32(133,176,142,255),_=>new Color32(0,0,0,0)};
            tex.SetPixels32(pixels); tex.Apply(false,true);
            var s=Sprite.Create(tex,new Rect(0,0,width,rows.Length),new Vector2(.5f,.5f),map.pixelsPerUnit,0,SpriteMeshType.FullRect);
            s.name=title; hearthInks.Add(s); hearthSheets.Add(tex);
            return s;
        }

        void ReleaseHearthInks()
        {
            foreach (var s in hearthInks) if (s) Destroy(s);
            foreach (var t in hearthSheets) if (t) Destroy(t);
        }

        void DrawFocus(float time)
        {
            var p=Owner(localResident).focus;
            if (p==null || !ResidentCanAct(localResident) || !CanHold(localResident))
            {
                if (targetSeal) targetSeal.enabled=false;
                return;
            }
            if (!targetSeal) targetSeal=Place("Выбранный житель",waxSeal,p.at,0,false);
            targetSeal.enabled=true;
            targetSeal.color=new Color(1,1,1,Mathf.Clamp01(p.figure.color.a));
            PoseFigure(targetSeal,p.at,38+1.1f*Mathf.Sin(time*3.5f),2);
        }
    }
}
