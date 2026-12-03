using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        // This clearing on the south path is connected to the square and lies outside the workshop yards.
        private static readonly Vector2 councilFireAt = new(914,1124);
        private const int CouncilBearings = 128;
        private const float CouncilBayPitch = 44, CouncilRowPitch = 43;
        private static readonly Vector2 CouncilFrontBay = new(912,1057);

        private sealed class CouncilSheet
        {
            internal readonly Texture2D texture;
            private readonly Sprite[] cuts;
            private readonly Vector2 pivot;
            private readonly int width, height, columns;
            internal CouncilSheet(string name, int w, int h, int cols, float pivotX, float pivotY)
            {
                texture=Resources.Load<Texture2D>("FordFlat/Council/"+name);
                if (!texture || texture.width!=w*cols || texture.height%h!=0)
                    throw new InvalidOperationException("Invalid council painting: "+name);
                width=w; height=h; columns=cols;
                pivot=new Vector2(pivotX/w,1-pivotY/h);
                cuts=new Sprite[columns*(texture.height/h)];
            }
            internal Sprite Frame(int index)
            {
                if (cuts[index]) return cuts[index];
                var rect=new Rect(index%columns*width,texture.height-(index/columns+1)*height,width,height);
                var frame=Sprite.Create(texture,rect,pivot,32,0,SpriteMeshType.FullRect);
                frame.name=texture.name+" "+index;
                cuts[index]=frame;
                return frame;
            }
            internal void Release()
            {
                foreach (var frame in cuts) if (frame) UnityEngine.Object.Destroy(frame);
            }
        }

        private sealed class CouncilActor
        {
            internal Resident person;
            internal Drawing costume;
            internal SpriteRenderer ink;
            internal Vector2 seat;
            internal bool figureWasVisible, handWasVisible;
        }

        private sealed class CouncilBay
        {
            internal Vector2 at;
            internal SpriteRenderer floor, west, east, beam, lever, memory;
            internal Resident exile;
            internal int job, day;
            internal bool bones;
            internal float started;
        }

        private CouncilSheet ringSheet, fireSheet, deckSheet, postSheet, beamSheet, leverSheet, memorySheet;
        private SpriteRenderer councilRing, councilFlame;
        private Fixture councilHearth;
        private bool councilLightVisible;
        private readonly List<CouncilActor> councilActors=new(8);
        private readonly List<CouncilBay> councilBays=new(7);
        private CouncilBay enactedBay;
        private Resident leverActor;
        private readonly List<Vector2> councilApproach=new(5);
        private float councilWalkLength;
        private float councilSavedZoom;
        private Vector2 councilSavedFocus;
        private bool CouncilClearingOccupied => councilActors.Count>0;

        // Leave an aisle between the 36-pixel beams, also when the next row opens.
        private static Vector2 CouncilBayAt(int index)
        {
            int column=index%3;
            return CouncilFrontBay+new Vector2((column==1?-1:column==2?1:0)*CouncilBayPitch,-CouncilRowPitch*(index/3));
        }

        private Vector2 CouncilLeverApproach
        {
            get
            {
                int count=councilBays.Count;
                bool extend=count>0 && councilBays[count-1].exile!=null;
                return CouncilBayAt(extend?count:Mathf.Max(0,count-1))+new Vector2(11,16);
            }
        }

        private static bool CouncilReservedForGathering(Vector2 p) =>
            (p-councilFireAt).sqrMagnitude<63*63 ||
            (Mathf.Abs(p.x-CouncilFrontBay.x)<CouncilBayPitch+30 && p.y>=CouncilFrontBay.y-2*CouncilRowPitch-16 && p.y<=CouncilFrontBay.y+20);

        private bool CouncilWorldBlocks(Vector2 p)
        {
            var d=p-councilFireAt;
            if (d.x*d.x/(21*21f)+d.y*d.y/(16*16f)<1) return true;
            foreach (var bay in councilBays)
            {
                d=p-bay.at;
                if (Mathf.Abs(d.x)<18 && Mathf.Abs(d.y)<11) return true;
            }
            return false;
        }

        private void PrepareCouncilWorld()
        {
            ringSheet=new CouncilSheet("EmberRing",62,60,16,31,32);
            fireSheet=new CouncilSheet("Fire",60,66,6,30,55);
            deckSheet=new CouncilSheet("Planks",48,48,16,24,28);
            postSheet=new CouncilSheet("Upright",20,66,16,10,59);
            beamSheet=new CouncilSheet("Lintel",52,80,16,26,75);
            leverSheet=new CouncilSheet("Latch",26,32,16,13,25);
            memorySheet=new CouncilSheet("Remembered",36,44,8,18,39);
            councilRing=CouncilInk("Круг из речного камня",ringSheet,councilFireAt);
            councilFlame=CouncilInk("Огонь лесного схода",fireSheet,councilFireAt);
            councilFlame.sharedMaterial.SetFloat("_FordSurface",3);
            councilHearth=new Fixture { position=Vector2Int.RoundToInt(councilFireAt), lit=true };
            AddCouncilBay();
            UpdateCouncilGround(Time.timeSinceLevelLoad);
            torchLightsDirty=true;
        }

        private SpriteRenderer CouncilInk(string title,CouncilSheet sheet,Vector2 at)
        {
            return Place(title,sheet.Frame(0),at,0,false);
        }

        private CouncilBay AddCouncilBay()
        {
            Vector2 at=CouncilBayAt(councilBays.Count);
            var bay=new CouncilBay {at=at,
                floor=CouncilInk("Помост · настил",deckSheet,at),
                west=CouncilInk("Помост · западный столб",postSheet,at),
                east=CouncilInk("Помост · восточный столб",postSheet,at),
                beam=CouncilInk("Помост · перевязь",beamSheet,at),
                lever=CouncilInk("Помост · рукоять",leverSheet,at),
                memory=CouncilInk("Помост · изгнанник",memorySheet,at)};
            bay.memory.enabled=false;
            councilBays.Add(bay);
            return bay;
        }

        private void BeginCouncilClearing(IReadOnlyList<Resident> participants)
        {
            if (CouncilClearingOccupied) FinishCouncilClearing();
            councilSavedFocus=cameraFocus;
            councilSavedZoom=villageCamera.orthographicSize;
            enactedBay=null; leverActor=null;
            for (int i=0;i<participants.Count;i++)
            {
                var person=participants[i];
                var costume=net ? library[Professions[NetActorTrade(person)]] : person.role;
                if (IsMonsterDrawing(costume) && person==watchHunter) costume=hunterCivilian;
                if (IsMonsterDrawing(costume) && person==localResident) costume=library[Professions[profession]];
                if (IsMonsterDrawing(costume) && person==secondTraveller) costume=library[Professions[otherPose.job]];
                float angle=Mathf.PI*.5f+i*2*Mathf.PI/participants.Count;
                var seat=councilFireAt+new Vector2(Mathf.Cos(angle)*55,Mathf.Sin(angle)*45);
                var ink=Place("У совещательного огня · "+costume.name,costume.Find("IdleSouth").frames[0],seat,0,false);
                var actor=new CouncilActor {person=person,costume=costume,ink=ink,seat=seat,figureWasVisible=person.figure.enabled};
                if (pocketOwners.TryGetValue(person,out var owner) && owner.hand)
                {
                    actor.handWasVisible=owner.hand.enabled;owner.hand.enabled=false;
                }
                person.figure.enabled=false;
                person.breath.enabled=false;
                councilActors.Add(actor);
            }
            if (targetSeal) targetSeal.enabled=false;
            if (travellerBadge) travellerBadge.enabled=false;
            cameraFocus=councilFireAt;
            UpdateCouncilWorld(Time.timeSinceLevelLoad);
        }

        private SpriteRenderer CouncilPortraitFigure(Resident person)
        {
            if (person==null) return null;
            foreach (var actor in councilActors) if (actor.person==person) return actor.ink;
            return person.figure;
        }

        private Vector2 CouncilSeatPosition(Resident person)
        {
            foreach (var actor in councilActors) if (actor.person==person) return actor.seat;
            return person!=null?person.at:councilFireAt;
        }

        private void StageCouncilExile(Resident exile,Resident keeper,int day)
        {
            if (exile==null) return;
            foreach (var occupied in councilBays) if (occupied.exile==exile) return;
            enactedBay=councilBays[councilBays.Count-1];
            if (enactedBay.exile!=null) enactedBay=AddCouncilBay();
            enactedBay.exile=exile; enactedBay.day=day; enactedBay.started=Time.timeSinceLevelLoad;
            foreach (var actor in councilActors)
                if(actor.person==exile) enactedBay.job=Mathf.Clamp(Array.IndexOf(Professions,actor.costume.name),0,5);
            leverActor=keeper==exile?null:keeper;
            if (leverActor!=null) PlanCouncilApproach(CouncilSeatPosition(leverActor),enactedBay.at+new Vector2(11,16));
        }

        private void PlanCouncilApproach(Vector2 start, Vector2 end)
        {
            councilApproach.Clear();
            councilApproach.Add(start);
            if (!OpenSegment(start,end))
            {
                // Bypass the burning logs and occupied bays. All points lie on the
                // assessed southern clearing and every proposed segment uses the actual passage mask.
                var gates=new List<Vector2>(17);
                for(int i=0;i<8;i++)
                {
                    float angle=i*Mathf.PI/4;
                    gates.Add(councilFireAt+new Vector2(64*Mathf.Cos(angle),52*Mathf.Sin(angle)));
                }
                for(int row=0;row<=councilBays.Count/3;row++)
                    foreach(int side in new[]{-1,1})
                        gates.Add(CouncilFrontBay+new Vector2(side*(CouncilBayPitch+24),16-row*CouncilRowPitch));
                bool found=false;
                float shortest=float.PositiveInfinity;
                Vector2 first=default,last=default;
                foreach(var a in gates)
                {
                    if (!OpenSegment(start,a)) continue;
                    foreach(var b in gates)
                    {
                        float distance=Vector2.Distance(start,a)+Vector2.Distance(a,b)+Vector2.Distance(b,end);
                        if (distance>=shortest || !OpenSegment(b,end) || !OpenSegment(a,b)) continue;
                        found=true;shortest=distance;first=a;last=b;
                    }
                }
                if (found)
                {
                    councilApproach.Add(first);
                    if(last!=first)councilApproach.Add(last);
                }
            }
            councilApproach.Add(end);councilWalkLength=0;
            for(int i=1;i<councilApproach.Count;i++)councilWalkLength+=Vector2.Distance(councilApproach[i-1],councilApproach[i]);
        }

        private Vector2 WalkToCouncilLever(float progress,out Vector2 aim)
        {
            float remaining=progress*councilWalkLength;
            for(int i=1;i<councilApproach.Count;i++)
            {
                var a=councilApproach[i-1];aim=councilApproach[i];
                float length=Vector2.Distance(a,aim);
                if (remaining<length) return Vector2.Lerp(a,aim,remaining/length);
                remaining-=length;
            }
            aim=enactedBay.at+new Vector2(11,5);
            return councilApproach[councilApproach.Count-1];
        }

        private void AgeCouncilEffigies(int day)
        {
            foreach (var bay in councilBays) if (bay.exile!=null && day>bay.day) bay.bones=true;
        }

        private void FinishCouncilClearing()
        {
            if (!CouncilClearingOccupied) return;
            foreach (var actor in councilActors)
            {
                actor.person.figure.enabled=actor.figureWasVisible;
                if (pocketOwners.TryGetValue(actor.person,out var owner) && owner.hand)
                    owner.hand.enabled=actor.handWasVisible;
                actor.ink.enabled=false;
                Destroy(actor.ink.gameObject);
            }
            councilActors.Clear();
            enactedBay=null;leverActor=null;
            villageCamera.orthographicSize=councilSavedZoom;
            // The second playable traveller may have taken the reins during the ballot.
            cameraFocus=localResident!=null?feet:councilSavedFocus;
            cameraVelocity=lead=leadVelocity=Vector2.zero;
            UpdateCamera(0);
        }

        private bool CouncilFireInView()
        {
            if (CouncilClearingOccupied) return true;
            float extent=villageCamera.orthographicSize*map.pixelsPerUnit;
            Vector2 delta=ToScreen(councilFireAt-cameraFocus);
            return Mathf.Abs(delta.x)<extent*villageCamera.aspect+150 && Mathf.Abs(delta.y)<extent+150;
        }

        private static string CouncilMotion(bool walk,string facing) => facing switch {
            "East"=>walk?"WalkEast":"IdleEast", "West"=>walk?"WalkWest":"IdleWest",
            "North"=>walk?"WalkNorth":"IdleNorth", _=>walk?"WalkSouth":"IdleSouth" };

        private void UpdateCouncilWorld(float time)
        {
            if (!councilRing) return;
            if (CouncilClearingOccupied)
            {
                float elapsed=enactedBay!=null?Mathf.Max(0,time-enactedBay.started):0;
                float toPlatform=enactedBay!=null?Mathf.SmoothStep(0,1,Mathf.Clamp01(elapsed/1.1f)):0;
                Vector2 centre=Vector2.Lerp(councilFireAt,enactedBay!=null?enactedBay.at:councilFireAt,toPlatform);
                cameraFocus=centre+FromScreen(Vector2.up*Mathf.Lerp(14,1,toPlatform));
                villageCamera.orthographicSize=Mathf.Max(councilSavedZoom,Mathf.Max(3.55f,2.85f/Mathf.Max(.4f,villageCamera.aspect)));
                villageCamera.transform.position=World(cameraFocus)+Vector3.back*10;
                foreach (var actor in councilActors)
                {
                    if (enactedBay!=null && actor.person==enactedBay.exile) {actor.ink.enabled=false;continue;}
                    Vector2 at=actor.seat;
                    Vector2 target=enactedBay==null?councilFireAt:enactedBay.at;
                    bool walking=false;
                    if (enactedBay!=null && actor.person==leverActor)
                    {
                        float stride=Mathf.SmoothStep(0,1,Mathf.Clamp01(elapsed/1.65f));
                        at=WalkToCouncilLever(stride,out target);
                        walking=stride<1;
                    }
                    string facing=FacingFire(ToScreen(target-at));
                    var motion=actor.costume.Find(CouncilMotion(walking,facing));
                    bool pull=actor.person==leverActor && elapsed>=1.65f && elapsed<2.30f;
                    if (pull) motion=actor.costume.Find("Work")??motion;
                    SetDrawing(actor.ink,motion.At(pull?elapsed-1.65f:time+actor.person.offset));
                    PoseFigure(actor.ink,at);
                }
            }
            if (CouncilFireInView()) UpdateCouncilGround(time);
        }

        private void PoseCouncilInk(SpriteRenderer ink,CouncilSheet sheet,int frame,Vector2 at,float lift=0,int bias=0)
        {
            var sprite=sheet.Frame(frame);
            if (ink.sprite!=sprite) SetDrawing(ink,sprite);
            PoseFigure(ink,at,lift,bias);
        }

        private void UpdateCouncilGround(float time)
        {
            int bearing=Mathf.RoundToInt(flatView.CameraAngle*(CouncilBearings/360f))&(CouncilBearings-1);
            PoseCouncilInk(councilRing,ringSheet,bearing,councilFireAt,0,-3);
            PoseCouncilInk(councilFlame,fireSheet,Mathf.FloorToInt(time*10)%12,councilFireAt,0,1);
            foreach (var bay in councilBays)
            {
                float elapsed=bay.exile==null?0:Mathf.Max(0,time-bay.started);
                int click=bay.exile==null?0:Mathf.RoundToInt(6*Mathf.SmoothStep(0,1,Mathf.InverseLerp(1.70f,2.12f,elapsed)));
                var back=bay.at+new Vector2(0,-3);
                PoseCouncilInk(bay.floor,deckSheet,bearing,bay.at,0,-22);
                PoseCouncilInk(bay.west,postSheet,bearing,back+new Vector2(-15,0));
                PoseCouncilInk(bay.east,postSheet,bearing,back+new Vector2(15,0));
                PoseCouncilInk(bay.beam,beamSheet,bearing,back,0,2);
                PoseCouncilInk(bay.lever,leverSheet,click*CouncilBearings+bearing,bay.at+new Vector2(11,5),0,1);
                if (bay.exile==null) continue;
                float settle=Mathf.InverseLerp(1.98f,2.27f,elapsed);
                float cloth=elapsed>2.12f && elapsed<3.15f?Mathf.Sin((elapsed-2.12f)*10)*Mathf.Exp(-(elapsed-2.12f)*4.6f):0;
                Vector2 contact=back+new Vector2(0,1);
                int facing=FacingFire(ToScreen(Vector2.up)) switch {"East"=>1,"North"=>2,"West"=>3,_=>0};
                int frame=(bay.bones?24:0)+bay.job*4+facing;
                bay.memory.enabled=true;
                PoseCouncilInk(bay.memory,memorySheet,frame,contact+FromScreen(new Vector2(cloth*.85f,0)),Mathf.Lerp(15,12.5f,settle),1);
                bay.memory.transform.localRotation=upright*Quaternion.Euler(0,0,cloth*2.2f);
            }
        }

        private void ReleaseCouncilWorld()
        {
            ringSheet?.Release(); fireSheet?.Release(); deckSheet?.Release(); postSheet?.Release();
            beamSheet?.Release(); leverSheet?.Release(); memorySheet?.Release();
        }
    }
}
