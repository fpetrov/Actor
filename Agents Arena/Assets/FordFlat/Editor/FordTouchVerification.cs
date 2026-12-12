using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using TouchPhase = UnityEngine.InputSystem.TouchPhase;

namespace Actor.Presentation.FordFlat.Editor
{
    // Runs the same EnhancedTouch, HUD and simulation update loop as the Android player.
    [InitializeOnLoad]
    public static class FordTouchVerification
    {
        private const string Pending="FordTouchVerification.Active";
        private const BindingFlags Members=BindingFlags.Instance|BindingFlags.Static|BindingFlags.Public|BindingFlags.NonPublic;
        private static FordVillage village;
        private static Touchscreen screen;
        private static readonly List<TouchState> queued=new();
        private static IEnumerator proof;
        private static int lastFrame;
        private static string output;
        static FordTouchVerification() => EditorApplication.update+=Tick;
        public static void Run()
        {
            EditorSceneManager.OpenScene(FordFlatBuild.Scene);
            SessionState.SetBool(Pending,true);
            EditorApplication.delayCall+=EditorApplication.EnterPlaymode;
        }
        private static object Read(object host,string name)
        {
            var t=host.GetType();
            return t.GetField(name,Members)?.GetValue(host) ?? t.GetProperty(name,Members)?.GetValue(host);
        }
        private static object Call(object host,string name,params object[] args)
            => host.GetType().GetMethod(name,Members).Invoke(host,args);
        private static void Check(bool ok,string description)
        {
            if(!ok) throw new InvalidDataException(description);
            Debug.Log("FORD_TOUCH_CHECK "+description);
        }
        private static void Tick()
        {
            if(!SessionState.GetBool(Pending,false) || !EditorApplication.isPlaying || Time.frameCount<=6 || lastFrame==Time.frameCount) return;
            lastFrame=Time.frameCount;
            try
            {
                if(proof==null)
                {
                    village=UnityEngine.Object.FindAnyObjectByType<FordVillage>();
                    if(village==null) return;
                    var args=Environment.GetCommandLineArgs(); int arg=Array.IndexOf(args,"-fordTouchProof");
                    output=arg>=0 ? args[arg+1] : Path.Combine(Path.GetTempPath(),"FordTouchProof");
                    Directory.CreateDirectory(output);
                    InputSystem.settings.editorInputBehaviorInPlayMode=InputSettings.EditorInputBehaviorInPlayMode.AllDeviceInputAlwaysGoesToGameView;
                    InputSystem.settings.backgroundBehavior=InputSettings.BackgroundBehavior.IgnoreFocus;
                    InputSystem.onBeforeUpdate+=FeedInPlayerLoop;
                    screen=InputSystem.AddDevice<Touchscreen>("FordTouchTestScreen");
                    Call(village,"EnableMobileTouch"); proof=Exercise();
                    village.StartCoroutine(RunInPlayerLoop());
                }
            }
            catch(Exception e) { Debug.LogException(e); Finish(1); }
        }
        private static IEnumerator RunInPlayerLoop()
        {
            while(true)
            {
                try { if(!proof.MoveNext()) break; }
                catch(Exception e) { Debug.LogException(e); Finish(1); yield break; }
                yield return null;
            }
            Finish(0);
        }
        private static void Finish(int status)
        {
            SessionState.SetBool(Pending,false);
            InputSystem.onBeforeUpdate-=FeedInPlayerLoop;
            if(village!=null) Call(village,"DisableMobileTouch");
            if(screen!=null) InputSystem.RemoveDevice(screen);
            EditorApplication.Exit(status);
        }
        private static void FeedInPlayerLoop()
        {
            if(InputState.currentUpdateType!=InputUpdateType.Dynamic) return;
            foreach(var touch in queued) InputSystem.QueueStateEvent(screen,touch);
            queued.Clear();
        }
        private static void Finger(int id, Vector2 hud,TouchPhase phase)
        {
            var input=Read(village,"mobileTouch");
            float scale=(float)Read(input,"Scale");
            var safe=(Rect)Read(input,"Surface");
            var raw=new Vector2(safe.xMin+scale*hud.x,safe.yMax-scale*hud.y);
            queued.Add(new TouchState {touchId=id,position=raw,phase=phase});
        }
        private static IEnumerator Exercise()
        {
            yield return null; yield return null;
            var input=Read(village,"mobileTouch");
            // After a session reconnect the lobby may open by default. Exercise walking first.
            village.GetType().GetField("onlineMenu",Members).SetValue(village,false);
            yield return null; yield return null;
            Vector2 stick=(Vector2)Read(input,"StickOrigin");
            var initial=(Vector2)Read(village,"feet");
            var safe=(Rect)Read(input,"Surface"); float scale=(float)Read(input,"Scale");
            float width=safe.width/scale,height=safe.height/scale;
            Vector2 Button(Key key)
            {
                for(int i=0;i<(int)Read(input,"ButtonCount");i++)
                {
                    var b=Call(input,"GetButton",i);
                    if((Key)Read(b,"key")==key) return ((Rect)Read(b,"area")).center;
                }
                throw new InvalidDataException("Missing touch binding "+key);
            }
            Debug.Log("FORD_TOUCH_GEOMETRY "+village.VerifyPhoneHudGeometry());
            for(int i=0;i<8;i++) yield return null;
            Capture("world");
            var openingTab=((Rect)Call(village,"LobbyTab")).center;
            Finger(18,openingTab,TouchPhase.Began); yield return null; yield return null;
            Finger(18,openingTab,TouchPhase.Ended); yield return null; yield return null;
            if((bool)Read(village,"OnlineMenuOpen")) Capture("lobby");
            Call(village,"CloseOnlineMenu"); yield return null; yield return null;
            Vector2 turn=Button(Key.E), turnBack=Button(Key.Q);
            Check(turn.x>turnBack.x && turnBack.x>width/2 && turn.y==turnBack.y,"both turn targets are in the right thumb cluster");

            var contact=stick+new Vector2(6,-63);
            Finger(11,contact,TouchPhase.Began);
            yield return null; yield return null;
            Check(((Vector2)Read(input,"Stick"))==Vector2.zero,"a touch in the expanded area starts centred");
            Finger(11,contact+Vector2.right*18,TouchPhase.Moved);
            Finger(22,turn,TouchPhase.Began);
            for(int i=0;i<5;i++) yield return null;
            var axis=(Vector2)Read(input,"Stick");
            Check(axis.x>.40f && axis.x<.68f && Mathf.Abs(axis.y)<.001f,"two simultaneous touches keep analogue walking active");
            Check((int)Read(village,"quarterTurn")==1,"second thumb rotates the production camera by 45 degrees");
            Check(Vector2.Distance(initial,(Vector2)Read(village,"feet"))>.05f,"real resident advances with the analogue stick");
            Vector2 motion=(Vector2)Call(village,"ReadNetworkDirection");
            Vector2 expected=(Vector2)Call(village,"FromScreen",axis);
            Check(Vector2.Distance(motion,expected)<.0001f,"client prediction receives the same rotated analogue vector");
            Finger(22,turn,TouchPhase.Ended);
            yield return null; yield return null;
            Check(((Vector2)Read(input,"Stick")).x>.4f && !Keyboard.current.eKey.isPressed,"lifting camera finger leaves movement held");
            Finger(23,turnBack,TouchPhase.Began);
            yield return null; yield return null;
            Check((int)Read(village,"quarterTurn")==0 && ((Vector2)Read(input,"Stick")).x>.4f && Keyboard.current.qKey.isPressed,
                "right-hand reverse arrow rotates back 45 degrees while left thumb walks");
            Finger(23,turnBack,TouchPhase.Ended);
            yield return null; yield return null;
            Check(!Keyboard.current.qKey.isPressed && ((Vector2)Read(input,"Stick")).x>.4f,"lifting reverse arrow keeps the left stick active");
            var anchored=(Vector2)Read(input,"StickOrigin");
            Finger(11,contact+Vector2.right*85,TouchPhase.Moved);
            yield return null; yield return null;
            Check(((Vector2)Read(input,"Stick")).x>.98f && ((Vector2)Read(input,"StickOrigin")).x>anchored.x,
                "the base follows the thumb past maximum travel");
            Finger(11,contact+Vector2.right*39,TouchPhase.Moved);
            yield return null; yield return null;
            Check(((Vector2)Read(input,"Stick")).x<-.20f,"reversing responds before returning to the first contact");
            Call(village,"AwardItem",FordItem.Oil,1);
            var belt=(Rect)Call(village,"BeltBounds",width,height);
            Vector2 slot=((Rect)Call(village,"PocketBounds",belt,0)).center;
            Finger(33,slot,TouchPhase.Began);
            yield return null; yield return null;
            Finger(33,slot,TouchPhase.Ended);
            yield return null; yield return null;
            Check((int)Read(village,"ActiveSlot")==0,"inventory tap equips while first finger still walks");
            Finger(11,stick,TouchPhase.Canceled);
            yield return null; yield return null;
            Check(((Vector2)Read(input,"Stick"))==Vector2.zero,"Android cancellation returns the joystick to neutral");
            Finger(44,slot,TouchPhase.Began);
            yield return null; yield return null;
            Finger(44,stick,TouchPhase.Moved);
            yield return null; yield return null;
            Check((bool)Read(village,"hudDragged") && ((Vector2)Read(input,"Stick"))==Vector2.zero,"an inventory drag crossing the stick remains owned by the inventory");
            Finger(44,stick,TouchPhase.Ended);
            yield return null; yield return null;
            Check((int)Call(village,"CountAt",0)==0,"dragging outside the belt drops the original slot stack");
            Vector2 pickup=Button(Key.Z);
            Check(Button(Key.E)==turn && Button(Key.Q)==turnBack,"turn target positions stay fixed as a contextual pickup appears");
            Finger(55,pickup,TouchPhase.Began); yield return null; yield return null;
            Finger(55,pickup,TouchPhase.Ended); yield return null; yield return null;
            Check((int)Call(village,"CountAt",0)>0,"context-sensitive pickup recovers the dropped item");
            Vector2 portrait=Button(Key.Tab); int profession=(int)Read(village,"profession");
            Finger(60,portrait,TouchPhase.Began); yield return null; yield return null;
            Finger(60,portrait,TouchPhase.Ended); yield return null; yield return null;
            Check((int)Read(village,"profession")!=profession,"tapping the profession portrait changes the player's trade");

            for(int trade=0;trade<6;trade++)
            {
                object bench=null;
                foreach(var site in (IList)Read(village,"worksites"))
                    if((int)Read(site,"trade")==trade) { bench=site; break; }
                if(bench==null) throw new InvalidDataException("Missing worksite "+trade);
                var door=(Vector2)Read(bench,"door");
                village.GetType().GetField("profession",Members).SetValue(village,trade);
                foreach(string field in new[]{"feet","previousFeet","cameraFocus"}) village.GetType().GetField(field,Members).SetValue(village,door);
                Call(village,"BeginWork",bench); yield return null; yield return null;
                int count=(int)Read(input,"ButtonCount");
                Check(count>=1 && (bool)Read(village,"CraftOpen") && !(bool)Read(input,"StickVisible"),"workbench "+trade+" replaces world controls with its tools");
                var first=Call(input,"GetButton",0);
                var key=(Key)Read(first,"key");
                var point=((Rect)Read(first,"area")).center;
                Finger(70,point,TouchPhase.Began); yield return null; yield return null;
                Check(Keyboard.current[key].isPressed,"workbench "+trade+" responds to held action");
                Finger(70,point,TouchPhase.Ended); yield return null; yield return null;
                if((bool)Read(village,"CraftOpen"))
                {
                    var work=Read(village,"work");
                    work.GetType().GetField("bench",Members).SetValue(work,null);
                }
                yield return null;
            }
            yield return null; yield return null;
            Capture("world");
            var tab=((Rect)Call(village,"LobbyTab")).center;
            Finger(85,tab,TouchPhase.Began); yield return null; yield return null;
            Finger(85,tab,TouchPhase.Ended); yield return null; yield return null;
            Check((bool)Read(village,"OnlineMenuOpen") && (int)Read(input,"ButtonCount")==0,"touch opens multiplayer lobby and releases gameplay bindings");
            Capture("lobby");
            yield return null; yield return null;
            Call(village,"CloseOnlineMenu");
            Call(village,"BeginWatch",false);
            village.GetType().GetField("timeOfDay",Members).SetValue(village,.67f);
            var bell=(Vector2)Read(village,"CouncilBellDoor");
            foreach(string field in new[]{"feet","previousFeet","cameraFocus"}) village.GetType().GetField(field,Members).SetValue(village,bell);
            yield return null; yield return null;
            var ring=Button(Key.C);
            Finger(90,ring,TouchPhase.Began); yield return null; yield return null;
            Finger(90,ring,TouchPhase.Ended); yield return null; yield return null;
            Check((bool)Read(village,"CouncilActive") && (int)Read(input,"ButtonCount")==0,"bell action opens the council and releases world controls");
            Call(village,"StepCouncil",3.1f);
            yield return null; yield return null;
            var bark=(Rect)Call(village,"CouncilBark",width,height);
            Vector2 reply=((Rect)Call(village,"CouncilReply",bark,1)).center;
            Finger(91,reply,TouchPhase.Began); yield return null; yield return null;
            Finger(91,reply,TouchPhase.Ended); yield return null; yield return null;
            var seat=Read(village,"CouncilLocalSeat");
            Check((string)Read(seat,"spoken")=="За мельницей слышался вой.","discussion touch posts the intended message above the local resident");
            var historyTab=((Rect)Call(village,"CouncilJournalTab",width)).center;
            Finger(94,historyTab,TouchPhase.Began); yield return null; yield return null;
            Finger(94,historyTab,TouchPhase.Ended); yield return null; yield return null;
            Check((bool)Read(village,"councilJournal") && (int)Read(village,"voiceReading")>0,
                "a tap opens the traveller's speech history at the fire");
            Capture("history");
            Call(village,"StepCouncil",(float)Read(village,"CouncilRemaining")+.1f); yield return null; yield return null;
            Check(!(bool)Read(village,"councilJournal"),"voting starts with an unobscured ballot");
            int seats=((IList)Read(village,"CouncilSeats")).Count;
            var tray=(Rect)Call(village,"CouncilTray",width,height,seats);
            var blank=((Rect)Call(village,"CouncilCard",tray,seats,seats)).center;
            Finger(92,blank,TouchPhase.Began); yield return null; yield return null;
            Finger(92,blank,TouchPhase.Ended); yield return null; yield return null;
            Check((int)Read(village,"councilChoice")==-1 && (int)Read(seat,"ballot")==-2,"tap selects abstention without casting prematurely");
            var confirm=((Rect)Call(village,"CouncilCastButton",tray)).center;
            Finger(95,historyTab,TouchPhase.Began); yield return null; yield return null;
            Finger(95,historyTab,TouchPhase.Ended); yield return null; yield return null;
            Check((bool)Read(village,"councilJournal"),"touch can review the discussion before confirming");
            Finger(96,historyTab,TouchPhase.Began); yield return null; yield return null;
            Finger(96,historyTab,TouchPhase.Ended); yield return null; yield return null;
            Check(!(bool)Read(village,"councilJournal") && (int)Read(village,"councilChoice")==-1 &&
                (int)Read(seat,"ballot")==-2,"closing history by touch leaves abstention unconfirmed");
            Finger(93,confirm,TouchPhase.Began); yield return null; yield return null;
            Finger(93,confirm,TouchPhase.Ended); yield return null; yield return null;
            Check((int)Read(seat,"ballot")==-1,"confirmation casts exactly the selected ballot");
            Capture("ballot");
            for(int i=0;i<5;i++) yield return null;
            Debug.Log("FORD_TOUCH_VERIFIED "+width+"×"+height+" HUD, "+Screen.width+"×"+Screen.height+" pixels");
        }
        private static void Capture(string name)
        {
            if(!Application.isBatchMode)
            {
                ScreenCapture.CaptureScreenshot(Path.Combine(output,name+".png"));
                return;
            }
            var view=typeof(EditorWindow).Assembly.GetType("UnityEditor.PlayModeView");
            var getter=view?.GetMethod("GetMainPlayModeViewTargetRenderTexture",Members);
            if(getter?.Invoke(null,null) is not RenderTexture target) return;
            var previous=RenderTexture.active;
            var photo=new Texture2D(target.width,target.height,TextureFormat.RGB24,false);
            try
            {
                RenderTexture.active=target;
                photo.ReadPixels(new Rect(0,0,photo.width,photo.height),0,0);
                photo.Apply();
                File.WriteAllBytes(Path.Combine(output,name+".png"),photo.EncodeToPNG());
            }
            finally { RenderTexture.active=previous; UnityEngine.Object.Destroy(photo); }
        }
    }
}
