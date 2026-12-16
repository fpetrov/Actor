using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;

namespace Actor.Presentation.FordFlat.Editor
{
    public static class FordCouncilHudVerification
    {
        const BindingFlags Members=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance|BindingFlags.Static;

        static object Read(object host,string name)
        {
            var type=host.GetType();
            var field=type.GetField(name,Members);
            return field!=null ? field.GetValue(host) : type.GetProperty(name,Members).GetValue(host);
        }
        static object Call(FordVillage village,string name,params object[] args) =>
            typeof(FordVillage).GetMethod(name,Members).Invoke(village,args);

        static IEnumerator KeyTap(Keyboard keys,Key key)
        {
            InputSystem.QueueStateEvent(keys,new KeyboardState(key)); yield return null; yield return null;
            InputSystem.QueueStateEvent(keys,new KeyboardState()); yield return null; yield return null;
        }
        static IEnumerator RawClick(Mouse mouse,Vector2 screen)
        {
            InputSystem.QueueStateEvent(mouse,new MouseState{position=screen}.WithButton(MouseButton.Left));
            yield return null; yield return null;
            InputSystem.QueueStateEvent(mouse,new MouseState{position=screen});
            yield return null; yield return null;
        }

        public static IEnumerator Check(FordVillage village,Keyboard keys,Mouse mouse,Action<string> record,string directory)
        {
            var others=new List<InputDevice>();
            foreach(var dev in InputSystem.devices) if(dev is Mouse && dev!=mouse && dev.enabled) others.Add(dev);
            try
            {
                foreach(var dev in others) InputSystem.DisableDevice(dev,true);
                mouse.MakeCurrent(); keys.MakeCurrent();
                var scenario=Play(village,keys,mouse,record,directory);
                while(scenario.MoveNext()) yield return null;
            }
            finally
            {
                foreach(var dev in others) if(dev.added) InputSystem.EnableDevice(dev);
            }
        }

        static void CheckPortrait(Rect face,Rect socket)
        {
            if (face.width!=24 || face.height!=24 || face.x!=Mathf.Round(face.x) || face.y!=Mathf.Round(face.y) ||
                face.xMin<socket.xMin+1 || face.yMin<socket.yMin+1 || face.xMax>socket.xMax-1 || face.yMax>socket.yMax-1)
                throw new InvalidDataException($"Portrait {face} is scaled, at a subpixel, or outside {socket}");
        }

        static IEnumerator Play(FordVillage v,Keyboard keys,Mouse mouse,Action<string> record,string directory)
        {
            void Expect(bool test,string msg)
            {
                if (!test) throw new InvalidDataException("Council HUD — "+msg);
                record(msg);
            }
            object Me()=>Read(v,"CouncilLocalSeat");
            string Phase()=>Read(v,"councilPhase").ToString();
            var people=(IList)Read(v,"CouncilSeats");
            var first=Me();
            yield return null;
            var surface=(Vector3)Read(v,"councilTestView");
            float width=surface.x,height=surface.y;
            // State events can pass through the Editor's dock and Retina coordinate conversion.
            // Two clicks in the empty left margin sample its actual transform, including the vertical origin.
            Vector2 a=new(32,120), b=new(85,200);
            var probe=RawClick(mouse,a); while(probe.MoveNext()) yield return null;
            var p=(Vector2)Read(v,"councilTestPointer");
            probe=RawClick(mouse,b); while(probe.MoveNext()) yield return null;
            var q=(Vector2)Read(v,"councilTestPointer");
            if (Mathf.Abs(q.x-p.x)<1 || Mathf.Abs(q.y-p.y)<1) throw new InvalidDataException("Virtual mouse did not reach the Game View");
            IEnumerator Click(Vector2 point) => RawClick(mouse,new Vector2(a.x+(point.x-p.x)*(b.x-a.x)/(q.x-p.x),
                a.y+(point.y-p.y)*(b.y-a.y)/(q.y-p.y)));
            Expect(Phase()=="Discussion" && first!=null,"Both local players reach the open council discussion");
            object named=null;
            Vector2 mentionPoint=Vector2.zero;
            foreach(var seat in people)
            {
                if (ReferenceEquals(seat,first)) continue;
                var figure=(SpriteRenderer)Call(v,"CouncilPortraitFigure",Read(seat,"person"));
                if (!figure || !figure.enabled) continue;
                var loc=v.villageCamera.WorldToViewportPoint(figure.transform.position+v.villageCamera.transform.up*.47f);
                var touch=new Vector2(loc.x*width,(1-loc.y)*height);
                if (touch.y<50 || touch.y>height-80 || touch.x<6 || touch.x>width-6) continue;
                named=seat; mentionPoint=touch; break;
            }
            Expect(named!=null,"The active camera exposes clickable villagers around the fire");
            var action=Click(mentionPoint); while(action.MoveNext()) yield return null;
            Expect((string)Read(v,"councilDraft")==(string)Call(v,"CouncilAccusationText",named) &&
                (int)Read(first,"accusation")==-1,"Clicking a villager drafts a named accusation and sends nothing yet");
            action=KeyTap(keys,Key.Escape); while(action.MoveNext()) yield return null;
            action=KeyTap(keys,Key.Enter); while(action.MoveNext()) yield return null;
            Expect((bool)Read(v,"CouncilTyping"),"Enter focuses the birch-bark letter");
            int direction=(int)Read(v,"quarterTurn");
            action=KeyTap(keys,Key.Q); while(action.MoveNext()) yield return null;
            foreach(char c in "Шёл к броду") InputSystem.QueueTextEvent(keys,c);
            yield return null; yield return null;
            Expect((int)Read(v,"quarterTurn")==direction && (string)Read(v,"councilDraft")=="Шёл к броду",
                "The Cyrillic letter preserves ё and captures the camera hotkey");
            action=KeyTap(keys,Key.Enter); while(action.MoveNext()) yield return null;
            Expect((string)Read(first,"spoken")=="Шёл к броду" && (float)Read(first,"speechUntil")>Time.timeSinceLevelLoad &&
                !(bool)Read(v,"CouncilTyping"),"Enter delivers the letter above its speaker and releases text input");
            action=KeyTap(keys,Key.F2); while(action.MoveNext()) yield return null;
            var second=Me();
            Expect(second!=null && !ReferenceEquals(first,second),"F2 switches authors without sharing their dialogue");
            var bark=(Rect)Call(v,"CouncilBark",width,height);
            var reply=(Rect)Call(v,"CouncilReply",bark,2);
            action=Click(reply.center); while(action.MoveNext()) yield return null;
            if ((string)Read(second,"spoken")!="Сегодня я никого не заподозрил." || (string)Read(first,"spoken")!="Шёл к броду")
                throw new InvalidDataException($"Council reply phase={Phase()} author={Read(Me(),"name")} " +
                    $"first={Read(first,"spoken")} second={Read(second,"spoken")} aim={reply.center} actual={Read(v,"councilTestPointer")} " +
                    $"mouse={mouse.position.ReadValue()} surface={surface} current={Mouse.current?.deviceId} expected={mouse.deviceId}");
            record("A quick remark belongs to the second speaker");
            action=KeyTap(keys,Key.Enter); while(action.MoveNext()) yield return null;
            for (int i=0; i<91; ++i) InputSystem.QueueTextEvent(keys,'Я');
            yield return null; yield return null;
            Expect((string)Read(v,"councilDraft")==new string('Я',90),
                "The council draft accepts all ninety letters allowed at the fire and rejects the next");
            action=KeyTap(keys,Key.Escape); while(action.MoveNext()) yield return null;
            Expect((string)Read(v,"councilDraft")=="" && !(bool)Read(v,"CouncilTyping"),
                "Escape folds the unfinished letter and restores camera control");
            action=KeyTap(keys,Key.Enter); while(action.MoveNext()) yield return null;
            InputSystem.QueueTextEvent(keys,'Н'); yield return null; yield return null;
            Call(v,"StepCouncil",61f); yield return null; yield return null;
            Expect(Phase()=="Discussion" && (bool)Read(v,"CouncilTyping") && (string)Read(v,"councilDraft")=="Н"
                && (float)Read(v,"CouncilPhaseLength")==120,
                "A player still owns their draft past the old sixty-second discussion limit");
            var history=(Rect)Call(v,"CouncilJournalTab",width);
            action=KeyTap(keys,Key.PageUp); while(action.MoveNext()) yield return null;
            int latest=(int)Read(v,"voiceReading");
            Expect((bool)Read(v,"councilJournal") && latest>=2,
                "Page Up opens the current traveller's record at the most recently heard line");
            action=KeyTap(keys,Key.LeftArrow); while(action.MoveNext()) yield return null;
            InputSystem.QueueTextEvent(keys,'Я'); yield return null; yield return null;
            Expect((int)Read(v,"voiceReading")==latest-1 && (string)Read(v,"councilDraft")=="Н",
                "Browsing earlier testimony leaves the draft untouched");
            var page=FordCouncilVerification.Photograph(v,directory,"02-personal-history",true);
            while(page.MoveNext()) yield return null;
            action=KeyTap(keys,Key.Enter); while(action.MoveNext()) yield return null;
            Expect(!(bool)Read(v,"councilJournal") && (bool)Read(v,"CouncilTyping") &&
                (string)Read(v,"councilDraft")=="Н" && (string)Read(second,"spoken")!="Н",
                "Enter returns from history without sending a draft");
            action=Click(history.center); while(action.MoveNext()) yield return null;
            Expect((bool)Read(v,"councilJournal"),"A click opens personal history while typing");
            Call(v,"StepCouncil",(float)Read(v,"CouncilRemaining")+.1f); yield return null; yield return null;
            Expect(Phase()=="Voting" && !(bool)Read(v,"CouncilTyping") && (string)Read(v,"councilDraft")=="" &&
                !(bool)Read(v,"councilJournal"),"Voting closes the journal and clears an unfinished message");
            var trades=new HashSet<int>();
            var identities=new HashSet<Vector2Int>();
            foreach(var seat in people)
            {
                int trade=(int)Read(seat,"trade"), likeness=(int)Read(seat,"likeness");
                trades.Add(trade);
                if(!identities.Add(new Vector2Int(trade,likeness)))
                    throw new InvalidDataException("Two villagers with the same trade share a ballot portrait");
            }
            Expect(trades.SetEquals(new[]{0,1,2,3,4,5}),"The photographed ballot includes all six professions");
            Expect(identities.Count>trades.Count,"Two villagers with the same profession have different portraits on this ballot");
            foreach(string space in new[]{"","Linear"})
            {
                var texture=Resources.Load<Texture2D>("FordFlat/Hearth/CouncilPortraits"+space);
                if (!texture || texture.width!=6*24 || texture.height!=3*24 || texture.mipmapCount!=1 ||
                    texture.filterMode!=FilterMode.Point || texture.wrapMode!=TextureWrapMode.Clamp)
                    throw new InvalidDataException("Missing or incorrectly sampled council portrait atlas "+space);
            }
            record("Both portrait atlases import at native resolution with point sampling and no mipmaps");
            for(int likeness=0;likeness<3;likeness++)
                for(int trade=0;trade<6;trade++)
                {
                    var uv=(Rect)Call(v,"CouncilFaceUV",trade,likeness);
                    if (!Mathf.Approximately(uv.x*6,trade) || !Mathf.Approximately(uv.y*3,2-likeness) ||
                        !Mathf.Approximately(uv.width*6,1) || !Mathf.Approximately(uv.height*3,1))
                        throw new InvalidDataException($"Council sampler reads the wrong art for trade {trade}, likeness {likeness}");
                }
            record("All eighteen resident portraits map to their own complete atlas cell");
            foreach(var size in new[]{new Vector2(320,360),new Vector2(360,360),new Vector2(444,360),new Vector2(620,360),new Vector2(961,541),new Vector2(1230,720), new Vector2(width,height)})
            {
                var layout=(Rect)Call(v,"CouncilTray",size.x,size.y,people.Count);
                var badge=(Rect)Call(v,"CouncilIdentity",size.x);
                var tab=(Rect)Call(v,"CouncilJournalTab",size.x);
                var clock=(Rect)Call(v,"CouncilHeader",size.x,true,true);
                if (tab.xMax>=clock.xMin || clock.xMax>=badge.xMin || clock.width<120 || tab.yMax>43)
                    throw new InvalidDataException("History covers the timer, a name or testimony at "+size);
                CheckPortrait((Rect)Call(v,"CouncilIdentityPortrait",badge),badge);
                var bounds=new List<Rect>();
                for(int i=0;i<=people.Count;i++)
                {
                    var card=(Rect)Call(v,"CouncilCard",layout,people.Count,i);
                    foreach(var previous in bounds) if(previous.Overlaps(card)) throw new InvalidDataException("Overlapping voter cards at "+size);
                    bounds.Add(card);
                    if (card.x<0 || card.y<36 || card.xMax>size.x || card.yMax>size.y) throw new InvalidDataException("Ballot outside "+size);
                    if (i<people.Count)
                    {
                        var face=(Rect)Call(v,"CouncilBallotPortrait",card);
                        CheckPortrait(face,card);
                        if (Mathf.Abs(face.center.x-card.center.x)>.5f)
                            throw new InvalidDataException("Off-centre portrait at "+size);
                    }
                }
            }
            record("Ballot and identity portraits land on whole pixels at native scale across narrow, odd and widescreen layouts");
            record("All portraits and the blank stone fit the ballot without intersecting other cards");
            var tray=(Rect)Call(v,"CouncilTray",width,height,people.Count);
            var own=(Rect)Call(v,"CouncilCard",tray,people.Count,(int)Read(second,"number")-1);
            action=Click(own.center); while(action.MoveNext()) yield return null;
            Expect((int)Read(v,"councilChoice")==-2 && (int)Read(second,"ballot")==-2,"Clicking one's own portrait cannot cast a vote");
            int target=(int)Read(first,"number")-1;
            action=KeyTap(keys,(Key)((int)Key.Digit1+target)); while(action.MoveNext()) yield return null;
            Expect((int)Read(v,"councilChoice")==target && (int)Read(second,"ballot")==-2,
                "A numbered key selects a portrait without casting it");
            action=Click(history.center); while(action.MoveNext()) yield return null;
            action=KeyTap(keys,Key.Digit0); while(action.MoveNext()) yield return null;
            Expect((bool)Read(v,"councilJournal") && (int)Read(v,"councilChoice")==target,
                "A number key cannot change a selection while reading");
            action=KeyTap(keys,Key.Enter); while(action.MoveNext()) yield return null;
            Expect(!(bool)Read(v,"councilJournal") && (int)Read(v,"councilChoice")==target &&
                (int)Read(second,"ballot")==-2,"Returning to the ballot preserves the choice without casting it");
            var photo=FordCouncilVerification.Photograph(v,directory,"03-selected-by-companion",true);
            while(photo.MoveNext()) yield return null;
            action=KeyTap(keys,Key.Digit0); while(action.MoveNext()) yield return null;
            var confirm=(Rect)Call(v,"CouncilCastButton",tray);
            action=Click(confirm.center); while(action.MoveNext()) yield return null;
            Expect((int)Read(second,"ballot")==-1,"The confirmation button casts a white stone for abstention");
            action=KeyTap(keys,Key.PageUp); while(action.MoveNext()) yield return null;
            Expect((bool)Read(v,"councilJournal"),"A voter can still read while waiting for others");
            action=KeyTap(keys,Key.F2); while(action.MoveNext()) yield return null;
            Expect(!(bool)Read(v,"councilJournal") && ReferenceEquals(Me(),first) &&
                (int)Read(first,"ballot")==-2 && (int)Read(second,"ballot")==-1 &&
                (int)Read(v,"councilChoice")==-2,"The first villager gets a fresh private ballot after switching back");
            var identity=(Rect)Call(v,"CouncilIdentity",width);
            var identityPortrait=(Rect)Call(v,"CouncilIdentityPortrait",identity);
            action=Click(identityPortrait.center); while(action.MoveNext()) yield return null;
            Expect(ReferenceEquals(Me(),second) && (int)Read(second,"ballot")==-1,
                "Clicking the upper-right portrait changes voter and preserves their sealed ballot");
            action=KeyTap(keys,Key.F2); while(action.MoveNext()) yield return null;
            action=Click(new Vector2(8,height*.68f)); while(action.MoveNext()) yield return null;
        }
    }
}
