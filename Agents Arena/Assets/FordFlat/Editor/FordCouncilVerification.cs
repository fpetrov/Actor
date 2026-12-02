using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using Object = UnityEngine.Object;

namespace Actor.Presentation.FordFlat.Editor
{
    // Run the real village and input handlers. Pin clocks and ballots only to reproduce rare outcomes.
    public static class FordCouncilVerification
    {
        public static void Run() => FordGuildVerification.Run();
        const BindingFlags Members = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;

        static object Read(object host, string name)
        {
            var field = host.GetType().GetField(name, Members);
            if (field != null) return field.GetValue(host);
            var property = host.GetType().GetProperty(name, Members);
            if (property == null) throw new MissingMemberException(host.GetType().Name, name);
            return property.GetValue(host);
        }

        static void Write(object host, string name, object value) => host.GetType().GetField(name, Members).SetValue(host, value);
        static object Invoke(object host, string name, params object[] args) => host.GetType().GetMethod(name, Members).Invoke(host, args);

        static IEnumerator Tap(Keyboard keys, Key key)
        {
            InputSystem.QueueStateEvent(keys, new KeyboardState(key));
            yield return null; yield return null;
            InputSystem.QueueStateEvent(keys, new KeyboardState());
            yield return null; yield return null;
        }

        static void Stand(FordVillage v, Vector2 at)
        {
            Write(v, "feet", at);
            Write(v, "previousFeet", at);
            Write(v, "cameraFocus", at);
            Write(Read(v, "localResident"), "at", at);
            Invoke(v, "UpdateCamera", 0f);
        }

        internal static IEnumerator Photograph(FordVillage v, string directory, string subject, bool withHud)
        {
            Directory.CreateDirectory(directory);
            string file = Path.Combine(directory, subject + ".png");
            if (!Application.isBatchMode && withHud)
            {
                ScreenCapture.CaptureScreenshot(file);
                for (int i=0; i<120 && !File.Exists(file); i++) yield return null;
                if (!File.Exists(file)) throw new IOException("Game View did not capture " + subject);
            }
            else
            {
                var cam = v.villageCamera;
                var old = RenderTexture.active;
                var target = cam.targetTexture;
                var surface = RenderTexture.GetTemporary(960, 640, 24, RenderTextureFormat.ARGB32);
                var image = new Texture2D(surface.width, surface.height, TextureFormat.RGBA32, false);
                try
                {
                    cam.targetTexture=surface;
                    cam.Render();
                    RenderTexture.active=surface;
                    image.ReadPixels(new Rect(0,0,surface.width,surface.height),0,0); image.Apply(false);
                    File.WriteAllBytes(file,image.EncodeToPNG());
                }
                finally
                {
                    cam.targetTexture=target;
                    RenderTexture.active=old;
                    RenderTexture.ReleaseTemporary(surface);
                    Object.Destroy(image);
                }
            }
        }

        static IEnumerator Survey(FordVillage v, string directory, string title)
        {
            int previous=(int)Read(v,"quarterTurn");
            for (int bearing=0; bearing<8; bearing++)
            {
                Write(v,"quarterTurn",bearing);
                Invoke(v,"UpdateView",0f,null);
                yield return null;
                if (title=="bell")
                    foreach (var resident in (IList)Read(v,"residents"))
                    {
                        var figure=(SpriteRenderer)Read(resident,"figure");
                        if (figure.enabled && Vector3.Dot(figure.transform.up,v.villageCamera.transform.up)<.999f)
                            throw new InvalidDataException("Villager leans with the camera at bell bearing "+bearing);
                    }
                var photo=Photograph(v,directory,title+"-"+bearing,false);
                while(photo.MoveNext()) yield return null;
            }
            Write(v,"quarterTurn",previous);
            Invoke(v,"UpdateView",0f,null);
            yield return null;
        }

        public static IEnumerator Check(FordVillage v, Keyboard keys, Mouse mouse, Action<string> record, string directory)
        {
            void Expect(bool condition, string note)
            {
                if (!condition) throw new InvalidDataException(note);
                record(note);
            }
            string Phase() => Read(v,"councilPhase").ToString();
            bool Ring() => (bool)Invoke(v,"TryRingCouncil");
            Vector2 Door() => (Vector2)Read(v,"CouncilBellDoor");
            IList Seats() => (IList)Read(v,"CouncilSeats");
            IList Bays() => (IList)Read(v,"councilBays");
            bool Open() => (bool)Read(v,"CouncilBellOpen");

            Invoke(v,"VerifyCouncilTallies",record);
            Stand(v,Door());
            Write(v,"timeOfDay",.66f);
            Expect(!Ring(),"The bell cannot convene a vote outside a watch");
            var run=Tap(keys,Key.F2); while(run.MoveNext()) yield return null;
            run=Tap(keys,Key.F3); while(run.MoveNext()) yield return null;
            for(int i=0;i<120;i++)
            {
                var next=Object.FindAnyObjectByType<FordVillage>();
                if(next && next!=v && (bool)Read(next,"WatchRunning")) { v=next; break; }
                yield return null;
            }
            Expect(v && (bool)Read(v,"WatchRunning") && Read(v,"secondTraveller")!=null,"F3 loads a fresh watch with both local travellers");
            Stand(v,Door());
            Expect(!Open() && !Ring(),"New watch reserves its morning for rune collection");
            Write(v,"timeOfDay",.82f);
            Expect(!Ring(),"A night bell cannot interrupt the hunt");
            Write(v,"timeOfDay",.65f);
            Stand(v,Door()+Vector2.right*120);
            Expect(!Ring(),"The rope cannot be pulled from across the village");
            Stand(v,Door()); yield return null;
            Expect(Open(),"The bell opens near evening");
            run=Photograph(v,directory,"01-bell-ready",true); while(run.MoveNext()) yield return null;
            run=Tap(keys,Key.C); while(run.MoveNext()) yield return null;
            Expect(Phase()=="Ringing" && !Ring(),"C at the belfry starts a single peal");
            var bell=(SpriteRenderer)Read(v,"bellArt");
            var frames=new HashSet<Sprite>();
            for(int i=0;i<36;i++) { yield return null; frames.Add(bell.sprite); }
            Expect(frames.Count>=4 && (int)Read(v,"councilStroke")>=0,"The real bell swings through four or more drawings and strikes");
            var day=(float)Read(v,"timeOfDay");
            run=Survey(v,directory,"bell"); while(run.MoveNext()) yield return null;
            Expect(day==(float)Read(v,"timeOfDay"),"The bell sequence holds the village clock");
            for(int i=0;i<160 && Phase()=="Ringing";i++) yield return null;
            Expect(Phase()=="Discussion" && (float)Read(v,"timeOfDay")>=.75f,"The evening call gathers the village at night");
            Expect(Seats().Count==((IList)Read(v,"residents")).Count && (bool)Read(v,"CouncilClearingOccupied"),"Everyone alive has a place at the forest fire");
            Expect((bool)Invoke(v,"CouncilWorldBlocks",new Vector2(914,1124)) &&
                   Invoke(v,"HeatAt",new Vector2(914,1150))!=null,"The fire has a solid hearth and a reachable warm edge");
            Vector4[] emitters=Shader.GetGlobalVectorArray("_FordTorches");
            Expect(Array.Exists(emitters,e=>e.x==914 && e.y==1124 && e.z>90),"The forest fire lights the ground through the village's pixel lighting shader");
            frames.Clear();
            var flame=(SpriteRenderer)Read(v,"councilFlame");
            for(int i=0;i<45;i++) { frames.Add(flame.sprite); yield return null; }
            Expect(frames.Count==12,"All twelve flame drawings are visible during discussion");
            run=Survey(v,directory,"fire"); while(run.MoveNext()) yield return null;
            run=Photograph(v,directory,"02-council-fire",true); while(run.MoveNext()) yield return null;
            var clock=(float)Read(v,"timeOfDay");
            var origin=(Vector2)Read(v,"feet");
            run=Tap(keys,Key.W); while(run.MoveNext()) yield return null;
            Expect(clock==(float)Read(v,"timeOfDay") && origin==(Vector2)Read(v,"feet"),"Walking and the night clock are suspended during discussion");
            run=FordCouncilHudVerification.Check(v,keys,mouse,record,directory);
            while(run.MoveNext()) yield return null;
            Expect(Phase()=="Voting","The timed discussion leads to ballots");
            run=Photograph(v,directory,"03-wax-ballots",true); while(run.MoveNext()) yield return null;
            var originalPortraits=new Dictionary<object,(string name,int trade,int likeness)>();
            foreach(var seat in Seats())
                originalPortraits[Read(seat,"person")]=((string)Read(seat,"name"),(int)Read(seat,"trade"),(int)Read(seat,"likeness"));
            object hunter=Read(v,"watchHunter");
            int victim=-1;
            for(int i=0;i<Seats().Count;i++)
            {
                var person=Read(Seats()[i],"person");
                if (!ReferenceEquals(person,hunter) && !ReferenceEquals(person,Read(v,"localResident")) &&
                    !ReferenceEquals(person,Read(v,"secondTraveller"))) { victim=i; break; }
            }
            Expect(victim>=0,"The fixture contains an ordinary villager and a separate disguised wolf");
            object outcast=Read(Seats()[victim],"person");
            ForceBallot(v,victim);
            Expect(Phase()=="Verdict","A strict plurality produces a verdict");
            var lever=(SpriteRenderer)Read(Bays()[0],"lever");
            var leverBefore=lever.sprite;
            for(int i=0;i<30;i++) yield return null;
            run=Photograph(v,directory,"04-verdict",true); while(run.MoveNext()) yield return null;
            run=Survey(v,directory,"verdict"); while(run.MoveNext()) yield return null;
            for(int i=0;i<40;i++) yield return null;
            Expect(lever.sprite!=leverBefore && ((SpriteRenderer)Read(Bays()[0],"memory")).enabled,"The survivor pulls the lever and the first memorial is displayed");
            for(int i=0;i<330 && Phase()=="Verdict";i++) yield return null;
            Expect(Phase()=="None" && (bool)Read(v,"WatchRunning") && !Ring(),"The first exile resumes the hunt and locks the bell for the night");
            Expect(Bays().Count==1 && ReferenceEquals(Read(Bays()[0],"exile"),outcast) && !(bool)Read(Bays()[0],"bones") && (bool)Invoke(v,"ResidentFallen",outcast),"The exiled resident is eliminated and remembered");
            Write(v,"timeOfDay",.24998f); yield return null; yield return null;
            Expect((int)Read(v,"watchDay")==2 && (bool)Read(Bays()[0],"bones") && (bool)Read(v,"WatchRunning"),"The next dawn ages the first memorial and allows a new council day");
            // Admit the second evening through the normal clock and cooldown.
            Stand(v,Door()); Write(v,"timeOfDay",.65f);
            Expect(!Open() && (float)Read(v,"councilReadyAt")>Time.timeSinceLevelLoad,"An early second evening still respects the independent bell cooldown");
            Write(v,"councilReadyAt",Time.timeSinceLevelLoad+.1f);
            for(int i=0;i<10 && !Open();i++) yield return null;
            Expect(Open() && Ring(),"The next eligible evening admits another valid bell");
            for(int i=0;i<150 && Phase()=="Ringing";i++) yield return null;
            Expect(Seats().Count==((IList)Read(v,"residents")).Count-1,"An outcast has no seat or ballot the following evening");
            foreach(var seat in Seats())
                if(originalPortraits[Read(seat,"person")]!=((string)Read(seat,"name"),(int)Read(seat,"trade"),(int)Read(seat,"likeness")))
                    throw new InvalidDataException("A surviving villager received a different name or portrait on the next evening");
            record("Every surviving villager keeps the same named portrait on the second evening");
            run=Photograph(v,directory,"05-next-evening",true); while(run.MoveNext()) yield return null;
            while(Phase()=="Discussion") Invoke(v,"StepCouncil",.5f);
            int enemy=-1;
            for(int i=0;i<Seats().Count;i++) if(ReferenceEquals(hunter,Read(Seats()[i],"person"))) enemy=i;
            Expect(enemy>=0,"The wolf still wears a villager's identity on the second ballot");
            ForceBallot(v,enemy);
            for(int i=0;i<111 && Phase()=="Verdict";i++) yield return null;
            run=Photograph(v,directory,"06-two-bays",true); while(run.MoveNext()) yield return null;
            run=Survey(v,directory,"two-bays"); while(run.MoveNext()) yield return null;
            for(int i=0;i<330 && Phase()=="Verdict";i++) yield return null;
            Expect(Read(v,"vigil").ToString()=="VillageWins" && Bays().Count==2 && (bool)Read(Bays()[0],"bones") && !(bool)Read(Bays()[1],"bones"),"Exiling the disguised wolf ends the watch with two distinct memorials");
            var more=FordVillage.VerifyCouncilContinuations(record,village=>Photograph(village,directory,"07-grown-scaffold",true));
            while(more.MoveNext()) yield return null;
            record("No runtime errors in the council scenario");
        }

        static void ForceBallot(FordVillage v,int target)
        {
            var seats=(IList)Read(v,"CouncilSeats");
            // Exercise the normal resolution and scene staging with reproducible votes instead of an AI preference.
            foreach(var seat in seats) Write(seat,"ballot",(int)Read(seat,"number")==target+1 ? -1 : target);
            for(int i=0;i<120 && Read(v,"councilPhase").ToString()=="Voting";i++) Invoke(v,"StepCouncil",.25f);
        }
    }
}
