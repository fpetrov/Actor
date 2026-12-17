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
    public static class FordHudVerification
    {
        private const BindingFlags Members = BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;
        public static IEnumerator Check(FordVillage village, Keyboard keys, Mouse mouse, Action<string> report)
        {
            // Native window events still arrive while Editor Play Mode sends the scripted drag.
            // Isolate that device, and use daylight so warming hands cannot legitimately stow the test stack.
            var others=new List<InputDevice>();
            foreach (var device in InputSystem.devices)
                if (device is Mouse && device!=mouse && device.enabled) others.Add(device);
            var clock=typeof(FordVillage).GetField("timeOfDay",Members);
            float saved=(float)clock.GetValue(village);
            try
            {
                foreach (var device in others) InputSystem.DisableDevice(device,true);
                mouse.MakeCurrent();
                clock.SetValue(village,.50f);
                yield return null; yield return null;
                var proof=Exercise(village,keys,mouse,report);
                while (proof.MoveNext()) yield return null;
            }
            finally
            {
                clock.SetValue(village,saved);
                foreach (var device in others) if (device.added) InputSystem.EnableDevice(device);
            }
        }
        private static IEnumerator Exercise(FordVillage village, Keyboard keys, Mouse mouse, Action<string> report)
        {
            var type=typeof(FordVillage);
            object Read(string name) => type.GetProperty(name,Members)?.GetValue(village) ?? type.GetField(name,Members)?.GetValue(village);
            object Call(string name,params object[] args) => type.GetMethod(name,Members).Invoke(village,args);
            void Assert(bool ok,string name)
            {
                if (!ok) throw new InvalidDataException("HUD — "+name);
                report(name);
            }
            float scale=(float)Read("HudScale"), w=Screen.width/scale,h=Screen.height/scale;
            var belt=(Rect)Call("BeltBounds",w,h);
            Vector2 Pocket(int i) => ((Rect)Call("PocketBounds",belt,i)).center;
            IEnumerator Pointer(Vector2 gui,bool down)
            {
                var screen=new Vector2(gui.x*scale,(h-gui.y)*scale);
                var state=new MouseState { position=screen }.WithButton(MouseButton.Left,down);
                InputSystem.QueueStateEvent(mouse,state); yield return null; yield return null;
            }
            IEnumerator KeyStroke(Key k)
            {
                InputSystem.QueueStateEvent(keys,new KeyboardState(k)); yield return null; yield return null;
                InputSystem.QueueStateEvent(keys,new KeyboardState()); yield return null; yield return null;
            }
            IEnumerator test;
            var first=(FordItem)Call("ItemAt",0); var second=(FordItem)Call("ItemAt",1);
            Assert(first!=FordItem.None && second==FordItem.Bread && (FordItem)Call("ItemAt",3)==FordItem.None,
                "HUD scenario has supplies from the verification fixture");
            test=Pointer(Pocket(0),true); while(test.MoveNext()) yield return null;
            test=Pointer(Pocket(0),false); while(test.MoveNext()) yield return null;
            Assert((int)Read("ActiveSlot")==0,"A single pointer click equips a real pocket");
            test=Pointer(Pocket(0),true); while(test.MoveNext()) yield return null;
            test=Pointer(Pocket(0),false); while(test.MoveNext()) yield return null;
            Assert((int)Read("ActiveSlot")==-1,"Clicking the selected pocket stows the held prop");
            test=KeyStroke(Key.Digit2); while(test.MoveNext()) yield return null;
            // Blending uses unscaled seconds. Two frames on a fast runner can
            // leave the brackets near pocket zero when this drag begins.
            float deadline = Time.realtimeSinceStartup + 2;
            while (Mathf.Abs((float)Read("pocketFocus") - 1f) > .001f && Time.realtimeSinceStartup < deadline)
                yield return null;
            Assert((int)Read("ActiveSlot") == 1 && Mathf.Abs((float)Read("pocketFocus") - 1f) <= .001f,
                "Selection settles over the source before dragging");
            Call("AwardItem",FordItem.Bread,2);
            int quantity=(int)Call("CountAt",1);
            test=Pointer(Pocket(1),true); while(test.MoveNext()) yield return null;
            test=Pointer(Pocket(3),true); while(test.MoveNext()) yield return null;
            Assert((bool)Read("hudDragged") && (int)Call("CountAt",1)==quantity,"Drag preview does not remove or duplicate the stack");
            test=Pointer(Pocket(3),false); while(test.MoveNext()) yield return null;
            Assert((int)Read("ActiveSlot")==3 && (int)Call("CountAt",3)==quantity && (int)Call("CountAt",1)==0,
                $"Dragging into another pocket moves the complete stack and keeps it equipped (hand {Read("ActiveSlot")}, source {Call("CountAt",1)}, destination {Call("CountAt",3)})");
            float transition=(float)Read("pocketFocus");
            Assert(transition>1 && transition<3,
                $"Selection brackets travel between equipped pockets across frames (focus {transition:F4})");
            var lining=new Vector2(belt.x+39,belt.center.y);
            test=Pointer(Pocket(3),true); while(test.MoveNext()) yield return null;
            test=Pointer(lining,true); while(test.MoveNext()) yield return null;
            test=Pointer(lining,false); while(test.MoveNext()) yield return null;
            Assert((int)Call("CountAt",3)==quantity,"Releasing in the stitching between pockets cancels the drag safely");
            var floor=new Vector2(belt.center.x,belt.y-32);
            test=Pointer(Pocket(3),true); while(test.MoveNext()) yield return null;
            test=Pointer(floor,true); while(test.MoveNext()) yield return null;
            test=Pointer(floor,false); while(test.MoveNext()) yield return null;
            Assert((int)Read("ActiveSlot")==-1 && (int)Call("CountAt",3)==0 && (int)Call("ItemCount",second)==0,
                "A release outside the belt drops the entire held stack onto the walkable map");
            test=KeyStroke(Key.Z); while(test.MoveNext()) yield return null;
            Assert((int)Call("ItemCount",second)==quantity,"The dropped stack can be picked up again with Z");
            Call("TakeItem",second,2);

            // Test actual dimensions used for hit testing, including minimum and Retina windows.
            foreach (var size in new[] {new Vector2(620,360),new Vector2(960,540),new Vector2(1440,900),new Vector2(1920,1080)})
            {
                float zoom=Mathf.Max(1,Mathf.Floor(Mathf.Min(size.x/620,size.y/360)));
                var b=(Rect)Call("BeltBounds",size.x/zoom,size.y/zoom);
                var guide=(Rect)Call("HelpWindow",size.x/zoom,size.y/zoom);
                if (b.xMin-68<0 || guide.y<0 || guide.x<0 || b.yMax>size.y/zoom) throw new InvalidDataException("HUD bounds at "+size);
                for (int i=0;i<5;i++)
                    if ((int)Call("PocketUnder",b,((Rect)Call("PocketBounds",b,i)).center)!=i) throw new InvalidDataException("Pocket hitbox at "+size);
            }
            report("Five hitboxes, rune seal and controls remain inside four tested window sizes");
            for (int angle=0;angle<360;angle+=5)
                for (int target=0;target<360;target+=15)
                {
                    var offset=(Vector2)(Quaternion.Euler(0,0,target)*Vector2.down);
                    var inView=(Vector2)(Quaternion.Euler(0,0,angle)*(Vector3)offset);
                    float expected=Mathf.Atan2(inView.x,-inView.y)*Mathf.Rad2Deg;
                    float result=(float)Call("CompassDeviation",(float)angle,offset);
                    if (Mathf.Abs(Mathf.DeltaAngle(result,expected))>.001f) throw new InvalidDataException("Compass marker diverged at "+angle+"/"+target);
                }
            report("Compass matches projected directions for 1,728 yaw/target pairs, including intermediate camera angles");
            foreach (int direction in new[] { -69, 0, 69 })
            {
                int left = -69;
                for (int i = 0; i < 6; i++)
                {
                    int marker = (int)Call("CompassMarkerSlot", direction, left, 69, 5 - i);
                    if (marker < left || marker > 69) throw new InvalidDataException("Compass markers overlap in direction " + direction);
                    left = marker + 8;
                }
            }
            report("Overlapping markers fit at the left edge, center and right edge of the compass");
            var mapDial = (Rect)Call("ChartDial", w);
            Assert(mapDial.yMin >= 0 && mapDial.yMax <= h && mapDial.xMin >= w - 120 && mapDial.xMax <= w &&
                   !mapDial.Overlaps((Rect)Call("HelpTab", w)) && !mapDial.Overlaps((Rect)Call("BellDial", w)),
                "The map dial fits in the upper right, clear of the guide and the bell");
            test=Pointer(floor,false); while(test.MoveNext()) yield return null;
        }
    }
}
