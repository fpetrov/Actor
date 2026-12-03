#if UNITY_ANDROID || UNITY_EDITOR
using System;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.EnhancedTouch;
using UnityEngine.InputSystem.LowLevel;
using FingerTouch = UnityEngine.InputSystem.EnhancedTouch.Touch;
using FingerPhase = UnityEngine.InputSystem.TouchPhase;

namespace Actor.Presentation
{
    // Touch ownership is fixed on finger-down. Moving an inventory drag over the stick or
    // replacing a contextual action under a held thumb must never reroute that contact.
    internal sealed class FordTouchInput : IDisposable
    {
        internal readonly struct Button
        {
            internal readonly Rect area;
            internal readonly Key key;
            internal readonly string glyph, label;
            internal Button(Rect area, Key key, string glyph, string label)
            { this.area=area; this.key=key; this.glyph=glyph; this.label=label; }
        }
        private enum Owner { None, Stick, Button, Pointer, Ignored }
        private struct Contact { internal int id; internal Owner owner; internal Key key; internal bool seen; }
        private readonly Contact[] fingers=new Contact[16];
        private readonly Keyboard keys;
        private readonly Mouse pointer;
        private readonly Button[] buttons=new Button[20];
        internal int ButtonCount { get; private set; }
        internal Button GetButton(int i) => buttons[i];
        internal bool Down(Key key) => key!=Key.None && keys[key].isPressed;
        internal Rect Surface { get; private set; }
        internal float Scale { get; private set; }
        internal bool StickVisible { get; private set; }
        internal Vector2 StickOrigin { get; private set; }
        private Vector2 restingOrigin, contactOrigin;
        private Rect stickArea;
        private Rect stickRingBounds;
        internal Vector2 Stick { get; private set; }
        internal const float Travel=31;
        internal int Page { get; private set; }
        private int mode=-1;
        private static readonly Vector2 Away = new(-10000,-10000);
        private Vector2 lastPointer=Away;
        private bool pointerMoved;

        internal FordTouchInput()
        {
            EnhancedTouchSupport.Enable();
            keys=InputSystem.AddDevice<Keyboard>("FordTouchKeys");
            pointer=InputSystem.AddDevice<Mouse>("FordTouchPointer");
        }
        internal void Layout(int nextMode, bool stickVisible, Vector2 stickOrigin, Rect walkArea)
        {
            if (mode!=nextMode)
            {
                Clear();
                Page=0;
                mode=nextMode;
            }
            StickVisible=stickVisible;
            restingOrigin=stickOrigin;
            stickArea=walkArea;
            const float ringRadius=42;
            stickRingBounds=Rect.MinMaxRect(ringRadius,walkArea.yMin,
                Mathf.Max(ringRadius,walkArea.xMax-ringRadius),walkArea.yMax-ringRadius);
            if(!stickVisible) ReleaseStick();
            else if(Stick==Vector2.zero && !Owns(Owner.Stick)) StickOrigin=restingOrigin;
            ButtonCount=0;
        }
        internal void Add(Rect area,Key key,string glyph=null,string label=null)
        {
            buttons[ButtonCount++]=new Button(area,key,glyph,label);
        }
        internal void LimitPage(int totalPages)
        {
            if (totalPages<=1 || Page>=totalPages) Page=0;
        }
        internal void Poll(Rect safe,float scale,Action cancelPointer)
        {
            Surface=safe; Scale=scale;
            pointerMoved=false;
            for (int i=0;i<fingers.Length;i++) fingers[i].seen=false;
            var touches=FingerTouch.activeTouches;
            for(int i=0;i<touches.Count;i++)
            {
                var touch=touches[i];
                var raw=touch.screenPosition;
                var hud=new Vector2(raw.x-safe.xMin,safe.yMax-raw.y)/scale;
                Track(touch.touchId,touch.phase,raw,hud,cancelPointer);
            }
            // Also covers OS/device interruption with no final Ended event.
            for(int i=0;i<fingers.Length;i++)
                if(!fingers[i].seen && fingers[i].owner!=Owner.None) Release(i,true,cancelPointer);
            Publish();
        }
        private void Track(int id,FingerPhase phase,Vector2 raw,Vector2 hud,Action cancelPointer)
        {
            int index=-1, free=-1;
            for(int i=0;i<fingers.Length;i++)
            {
                if(fingers[i].owner==Owner.None) { if(free<0) free=i; }
                else if(fingers[i].id==id) { index=i; break; }
            }
            if(index<0)
            {
                if(phase!=FingerPhase.Began || free<0) return;
                index=free;
                fingers[index]=Capture(id,hud);
            }
            ref var contact=ref fingers[index];
            contact.seen=true;
            if(contact.owner==Owner.Pointer)
            {
                lastPointer=raw;
                pointerMoved=true;
            }
            if(phase==FingerPhase.Ended || phase==FingerPhase.Canceled)
            {
                Release(index,phase==FingerPhase.Canceled,cancelPointer);
                return;
            }
            if(contact.owner==Owner.Stick && StickVisible)
            {
                Vector2 drag=hud-contactOrigin;
                Vector2 tip=Vector2.ClampMagnitude(drag,Travel);
                // The ring walks with the thumb beyond its travel. Reversing direction
                // reacts immediately instead of dragging back to the initial contact.
                contactOrigin+=drag-tip;
                StickOrigin=new Vector2(Mathf.Clamp(contactOrigin.x,stickRingBounds.xMin,stickRingBounds.xMax),
                    Mathf.Clamp(contactOrigin.y,stickRingBounds.yMin,stickRingBounds.yMax));
                float speed=Mathf.InverseLerp(.12f,1f,tip.magnitude/Travel);
                Stick=tip.normalized*speed;
            }
        }
        private Contact Capture(int id,Vector2 hud)
        {
            var result=new Contact { id=id, owner=Owner.Ignored };
            for(int i=0;i<ButtonCount;i++)
            {
                if(!buttons[i].area.Contains(hud)) continue;
                result.owner=Owner.Button; result.key=buttons[i].key;
                if(result.key==Key.None) Page++;
                return result;
            }
            if(StickVisible && stickArea.Contains(hud))
            {
                if(!Owns(Owner.Stick))
                {
                    contactOrigin=hud;
                    result.owner=Owner.Stick;
                }
                return result;
            }
            if(!Owns(Owner.Pointer)) result.owner=Owner.Pointer;
            return result;
        }
        private bool Owns(Owner owner)
        {
            for(int i=0;i<fingers.Length;i++) if(fingers[i].owner==owner) return true;
            return false;
        }
        private void Release(int index,bool cancel,Action cancelPointer)
        {
            if(fingers[index].owner==Owner.Stick) ReleaseStick();
            if(fingers[index].owner==Owner.Pointer && cancel) cancelPointer();
            fingers[index]=default;
        }
        private void ReleaseStick()
        {
            Stick=Vector2.zero;
            StickOrigin=restingOrigin;
        }
        private void Publish()
        {
            KeyboardState pressed=default;
            // Keep the device's Android Back/Escape working alongside simulated buttons.
            var hardware=Keyboard.current;
            if(hardware!=null && hardware!=keys && hardware.escapeKey.isPressed) pressed.Set(Key.Escape,true);
            for(int i=0;i<fingers.Length;i++)
            {
                var finger=fingers[i];
                if(finger.owner==Owner.Button && finger.key!=Key.None) pressed.Set(finger.key,true);
            }
            bool held=Owns(Owner.Pointer);
            if(!held && !pointerMoved) lastPointer=Away;
            var state=new MouseState { position=lastPointer }.WithButton(MouseButton.Left,held);
            InputState.Change(keys,ref pressed);
            InputState.Change(pointer,ref state);
            keys.MakeCurrent();
            pointer.MakeCurrent();
        }
        internal void Clear()
        {
            Array.Clear(fingers,0,fingers.Length);
            ReleaseStick(); pointerMoved=false; lastPointer=Away;
            InputState.Change(keys,default(KeyboardState));
            InputState.Change(pointer,new MouseState {position=Away});
        }
        public void Dispose()
        {
            InputSystem.RemoveDevice(keys);
            InputSystem.RemoveDevice(pointer);
            EnhancedTouchSupport.Disable();
        }
    }
}
#endif
