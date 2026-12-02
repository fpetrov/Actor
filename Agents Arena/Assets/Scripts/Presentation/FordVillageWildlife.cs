using System;
using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum Species { Hare, Bird, Firefly }
        private sealed class Animal
        {
            public Species species;
            public int networkId, drawingKind;
            public Motion idle, travel, hop, gather;
            public Motion currentPose;
            public float poseTime, crouchTime, boundDistance, boundDuration;
            public int landingWaypoint;
            public Vector2 segmentStart;
            public float distanceAtSegmentStart;
            public SpriteRenderer ink;
            public Vector2 at, home, destination, drift = Vector2.right;
            public float depart, decide, phase, lift, fright, fade = 1;
            public bool fleeing;
            public readonly List<Vector2> route = new();
            public int waypoint, cornerChoice;
        }

        private readonly List<Animal> fauna = new();
        private int nextAnimalIdentity;
        private static readonly string[] BirdNames = { "Robin", "Tit", "Magpie" };
        private static readonly Vector2Int[] TrailSteps = { Vector2Int.left, Vector2Int.right, Vector2Int.up, Vector2Int.down,
            new(-1,-1), new(1,-1), new(-1,1), new(1,1) };
        private byte[] trail;
        private int trailWidth, trailHeight, searchId;
        private int[] queue, parentNode, visited;
        private float nextWildSpawn;
        private readonly Vector4[] wildLights = new Vector4[16];
        private static readonly int WildLightsId = Shader.PropertyToID("_FordWildLights");
        private static readonly int WildCountId = Shader.PropertyToID("_FordWildCount");

        private void PrepareWilds()
        {
            wildMap = JsonUtility.FromJson<TrailMap>(runeClearings.text);
            trail = hareTrails.bytes;
            trailWidth = (map.width + wildMap.step - 1) / wildMap.step;
            trailHeight = (map.height + wildMap.step - 1) / wildMap.step;
            if (trail.Length != trailWidth * trailHeight) throw new InvalidOperationException("Hare trails do not match village dimensions.");
            queue = new int[trail.Length]; parentNode = new int[trail.Length]; visited = new int[trail.Length];
            // Residents of the outlying meadows are already there when the player arrives.
            for (int i = 0; i < 26; i++)
                TryWildSpawn(feet, false, i % 3 == 0 ? Species.Hare : Species.Bird, Time.timeSinceLevelLoad);
        }

        private int Node(Vector2 p)
        {
            int x = Mathf.Clamp(Mathf.RoundToInt(p.x / wildMap.step), 0, trailWidth-1);
            int y = Mathf.Clamp(Mathf.RoundToInt(p.y / wildMap.step), 0, trailHeight-1);
            return x + y * trailWidth;
        }

        private Vector2 TrailPoint(int n) => new((n % trailWidth) * wildMap.step, (n / trailWidth) * wildMap.step);

        private bool OpenNode(int x, int y) => x >= 0 && y >= 0 && x < trailWidth && y < trailHeight && trail[x + y*trailWidth] != 0;

        private bool Outskirts(Vector2 p)
        {
            Vector2 d = p - new Vector2(980,750);
            return d.x*d.x/(318*318) + d.y*d.y/(235*235) > 1;
        }

        private Vector2 ViewHalf => new(villageCamera.orthographicSize * map.pixelsPerUnit * villageCamera.aspect,
                                        villageCamera.orthographicSize * map.pixelsPerUnit);

        private bool OutsideView(Vector2 p, float padding)
        {
            Vector2 delta = ToScreen(p - cameraFocus), half = ViewHalf;
            return Mathf.Abs(delta.x) > half.x + padding || Mathf.Abs(delta.y) > half.y + padding;
        }

        private bool TryWildSpawn(Vector2 centre, bool nearby, Species species, float time)
        {
            for (int attempt=0; attempt<36; attempt++)
            {
                Vector2 at = nearby ? centre + FromScreen(new Vector2(Between(-1,1)*(ViewHalf.x+95), Between(-1,1)*(ViewHalf.y+85)))
                    : new Vector2(Between(38,map.width-38), Between(38,map.height-38));
                int node = Node(at); at = TrailPoint(node);
                if (trail[node] == 0 || !Outskirts(at) || !OutsideView(at,18) || AltarBlocks(at)) continue;
                int crowd = 0;
                foreach (var other in fauna)
                {
                    float d=(other.at-at).sqrMagnitude;
                    if (d<25*25 || (d<145*145 && ++crowd>7)) { crowd=100; break; }
                }
                if (crowd>7) continue;
                int count = species == Species.Firefly ? weather.Next(3,6) : 1;
                for (int j=0;j<count;j++)
                {
                    var pos = species == Species.Firefly ? at + new Vector2(Between(-9,9),Between(-6,6)) : at;
                    string name = species == Species.Hare ? "Hare" : species == Species.Bird ? BirdNames[weather.Next(3)] : "Glowworm";
                    var drawing = library[name];
                    var idle = drawing.Find(species == Species.Hare ? "Listen" : species == Species.Bird ? "Perch" : "Drift");
                    var travel = drawing.Find(species == Species.Hare ? "Bound" : species == Species.Bird ? "Flight" : "Drift");
                    var ink = Place(name, idle.frames[0], pos, 0, false);
                    var a = new Animal { species=species, networkId=++nextAnimalIdentity, drawingKind=Array.IndexOf(NetSpecies,name), idle=idle, travel=travel, ink=ink,
                        hop=species == Species.Bird ? drawing.Find("Hop") : null,
                        gather=species == Species.Hare ? drawing.Find("Gather") : null,
                        home=pos, at=pos, destination=pos, decide=time+Between(.5f,3), depart=time+Between(21,52),
                        phase=Between(0,6), lift=species==Species.Firefly ? Between(6,13) : 0 };
                    fauna.Add(a);
                    PoseFigure(ink,pos,a.lift);
                }
                return true;
            }
            return false;
        }

        private Vector2 EscapeCorner(Vector2 at, int alternate = 0)
        {
            var local = ToScreen(at-cameraFocus);
            var half = ViewHalf + new Vector2(43,43);
            var offset = new Vector2(local.x < 0 ? -half.x : half.x, local.y < 0 ? -half.y : half.y);
            bool crossX = Mathf.Abs(local.x)*half.x < Mathf.Abs(local.y)*half.y;
            if (alternate == 3 || alternate == (crossX ? 1 : 2)) offset.x = -offset.x;
            if (alternate == 3 || alternate == (crossX ? 2 : 1)) offset.y = -offset.y;
            return cameraFocus + FromScreen(offset);
        }

        // Breadth-first paths use the same connected component as the human spawn. A diagonal
        // may only cross a square with both side cells free, so a hare cannot cut through a corner.
        private void HareRoute(Animal a, Vector2 target)
        {
            a.route.Clear(); a.waypoint=0;
            int start=Node(a.at), goal=Node(target);
            if (trail[start]==0) return;
            int head=0, tail=1, best=start;
            float nearest=(TrailPoint(start)-target).sqrMagnitude;
            queue[0]=start; visited[start]=++searchId; parentNode[start]=-1;
            while(head<tail && head<8000)
            {
                int cur=queue[head++], cx=cur%trailWidth, cy=cur/trailWidth;
                if (cur==goal) { best=cur; break; }
                foreach(var step in TrailSteps)
                {
                    int nx=cx+step.x, ny=cy+step.y;
                    if (!OpenNode(nx,ny) || (step.x!=0 && step.y!=0 && (!OpenNode(nx,cy)||!OpenNode(cx,ny)))) continue;
                    int next=nx+ny*trailWidth;
                    if(visited[next]==searchId) continue;
                    visited[next]=searchId;
                    Vector2 p=TrailPoint(next);
                    if (AltarBlocks(p)) continue;
                    parentNode[next]=cur; queue[tail++]=next;
                    float d=(p-target).sqrMagnitude;
                    if(d<nearest) { nearest=d; best=next; }
                }
            }
            for(int n=best;n!=start;n=parentNode[n]) a.route.Add(TrailPoint(n));
            a.route.Reverse();
        }

        private void Flee(Animal a,float time)
        {
            a.fleeing=true; a.fright=time;
            a.destination=EscapeCorner(a.at);
            if(a.species==Species.Hare)
            {
                // A foraging hare has one landing picked out. Finish it before turning to flee.
                a.decide = time;
                if (a.boundDistance == 0) HareRoute(a, a.destination);
            }
            else if(a.species==Species.Firefly)
                a.drift=(a.at-feet+new Vector2(Between(-18,18),Between(-18,18))).normalized*Between(18,36);
        }

        // The forward movement peaks in mid-air. Both ends of the curve have
        // zero velocity, so the paws can push off and land without sliding.
        private static float JumpProgress(float phase) => phase - Mathf.Sin(phase * 2 * Mathf.PI) / (2 * Mathf.PI);

        private bool HareCanCross(Vector2 from, Vector2 to)
        {
            int previous = Node(from);
            int samples = Mathf.Max(1, Mathf.CeilToInt(Vector2.Distance(from, to) / 2));
            for (int i = 1; i <= samples; i++)
            {
                Vector2 p = Vector2.Lerp(from, to, (float)i / samples);
                int node = Node(p);
                if (trail[node] == 0 || !CanStand(p)) return false;
                int x = node % trailWidth, y = node / trailWidth;
                if (node != previous && (!OpenNode(previous % trailWidth, y) || !OpenNode(x, previous / trailWidth)))
                    return false;
                previous = node;
            }
            return true;
        }

        private void ChooseForageHop(Animal a)
        {
            a.route.Clear();
            a.waypoint = 0;
            float angle = Between(0, 2 * Mathf.PI);
            for (int i = 0; i < 12; i++, angle += Mathf.PI / 6)
            {
                var direction = new Vector2(Mathf.Cos(angle), Mathf.Sin(angle));
                var landing = TrailPoint(Node(a.at + direction * Between(26, 38)));
                if ((landing - a.home).sqrMagnitude > 60 * 60 || (landing - a.at).sqrMagnitude < 24 * 24)
                    continue;
                if (!HareCanCross(a.at, landing)) continue;
                a.route.Add(landing);
                break;
            }
        }

        private void BeginBound(Animal a)
        {
            a.segmentStart = a.at;
            a.distanceAtSegmentStart = 0;
            a.landingWaypoint = a.waypoint;
            a.boundDistance = Vector2.Distance(a.at, a.route[a.waypoint]);
            float duration = a.travel.length / (a.fleeing ? 1f : .74f);
            float reach = duration * (a.fleeing ? 116 : 52);
            while (a.landingWaypoint + 1 < a.route.Count)
            {
                float next = Vector2.Distance(a.route[a.landingWaypoint], a.route[a.landingWaypoint + 1]);
                if (a.boundDistance + next > reach) break;
                a.boundDistance += next;
                a.landingWaypoint++;
            }
            a.boundDuration = duration * Mathf.Lerp(.62f, 1, a.boundDistance / reach);
            a.currentPose = a.travel;
            a.poseTime = 0;
        }

        private void AdvanceBound(Animal a, float time, float dt)
        {
            a.poseTime = Mathf.MoveTowards(a.poseTime, a.travel.length, dt * a.travel.length / a.boundDuration);
            bool landed = a.poseTime == a.travel.length;
            float travelled = a.boundDistance * JumpProgress(a.poseTime / a.travel.length);
            // Sample from takeoff each frame. Even the last fraction of a pixel lands exactly
            // on its waypoint, regardless of how many frames the flight took.
            while (a.waypoint <= a.landingWaypoint)
            {
                Vector2 end = a.route[a.waypoint];
                float length = Vector2.Distance(a.segmentStart, end);
                float segmentEnd = a.distanceAtSegmentStart + length;
                bool reached = landed || travelled >= segmentEnd;
                Vector2 next = reached ? end : Vector2.Lerp(a.segmentStart, end, (travelled - a.distanceAtSegmentStart) / length);
                if (!HareCanCross(a.at, next))
                {
                    a.route.Clear();
                    a.waypoint = 0;
                    a.boundDistance = a.crouchTime = 0;
                    a.currentPose = a.idle;
                    a.poseTime = time + a.phase;
                    a.decide = time + (a.fleeing ? .08f : .75f);
                    return;
                }
                a.at = next;
                if (!reached) break;
                a.segmentStart = end;
                a.distanceAtSegmentStart = segmentEnd;
                a.waypoint++;
            }
            if (landed) a.boundDistance = 0;
        }

        private void StepHare(Animal a,float time,float dt)
        {
            if(a.boundDistance == 0 && a.waypoint == a.route.Count && time >= a.decide)
            {
                if (a.fleeing)
                {
                    HareRoute(a, EscapeCorner(a.at, a.cornerChoice));
                    if (a.route.Count == 0) a.cornerChoice = (a.cornerChoice + 1) % 4;
                    a.decide = time + .26f;
                }
                else
                {
                    ChooseForageHop(a);
                    a.decide = time + (a.route.Count == 0 ? .75f : Between(2.3f, 5.2f));
                }
            }
            if (a.boundDistance == 0)
            {
                bool hasPath = a.waypoint < a.route.Count;
                a.crouchTime = Mathf.MoveTowards(a.crouchTime, hasPath ? a.gather.length : 0, dt);
                a.currentPose = a.crouchTime > 0 ? a.gather : a.idle;
                a.poseTime = a.crouchTime > 0 ? a.crouchTime : time + a.phase;
                if (hasPath && a.crouchTime == a.gather.length) BeginBound(a);
            }
            if (a.boundDistance > 0) AdvanceBound(a, time, dt);
            if(a.fleeing && !OutsideView(a.at,9) && time-a.fright>1 && a.route.Count==a.waypoint &&
                (a.at.x<=18 || a.at.y<=18 || a.at.x>=map.width-18 || a.at.y>=map.height-18)) a.fade-=dt*2;
        }

        private void UpdateWildlife(float time,float dt)
        {
            if (time>=nextWildSpawn)
            {
                nextWildSpawn=time+Between(1.1f,2.7f);
                if(fauna.Count<54)
                {
                    double pick=weather.NextDouble();
                    var kind=MoonIsUp&&pick<.43 ? Species.Firefly : pick>.73 ? Species.Hare : Species.Bird;
                    TryWildSpawn(feet,true,kind,time);
                }
            }
            for(int i=fauna.Count-1;i>=0;i--)
            {
                var a=fauna[i];
                float fear=a.species==Species.Hare?54 : a.species==Species.Bird?44:22;
                if(!a.fleeing && ((NetAuthority ? NetFrightened(a.at,fear) : (a.at-feet).sqrMagnitude < fear*fear) || time>=a.depart || a.species==Species.Firefly && !MoonIsUp)) Flee(a,time);
                var before=a.at;
                bool air=a.species==Species.Firefly;
                if(a.species==Species.Hare) StepHare(a,time,dt);
                else if(air)
                {
                    if(a.fleeing) { a.at+=a.drift*dt; a.lift+=6*dt; a.fade=Mathf.Clamp01(1-(time-a.fright)/1.05f); }
                    else a.at=a.home+new Vector2(6*Mathf.Sin(time*.74f+a.phase),4*Mathf.Cos(time*.91f+2*a.phase));
                }
                else if(a.fleeing)
                {
                    if((a.at-a.destination).sqrMagnitude<12*12) a.destination=EscapeCorner(a.at);
                    a.at=Vector2.MoveTowards(a.at,a.destination,112*dt);
                    a.lift=Mathf.MoveTowards(a.lift,23,24*dt);
                }
                else
                {
                    if(time>=a.decide) { a.destination=a.home+new Vector2(Between(-14,14),Between(-8,8)); a.decide=time+Between(1.6f,4); }
                    a.at=Vector2.MoveTowards(a.at,a.destination,12*dt);
                }
                if(a.fade<=0 || a.fleeing && !air && OutsideView(a.at+FromScreen(Vector2.down*a.lift),17) && time-a.fright>.16f)
                {
                    Destroy(a.ink.gameObject); fauna.RemoveAt(i); continue;
                }
                var motion=a.at-before;
                if(!air && motion.sqrMagnitude>.0001f) a.drift=motion.normalized;
                a.ink.flipX=!air&&ToScreen(a.drift).x<0;
                if (a.species != Species.Hare)
                {
                    Motion pose = a.species == Species.Bird && a.fleeing ? a.travel
                        : a.species == Species.Bird && motion.sqrMagnitude > .00001f ? a.hop : a.idle;
                    if (a.currentPose != pose)
                    {
                        a.currentPose = pose;
                        a.poseTime = pose == a.idle ? a.phase : 0;
                    }
                    a.poseTime += dt;
                }
                SetDrawing(a.ink, a.currentPose.At(a.poseTime));
                a.ink.color=new Color(1,1,1,a.fade);
                PoseFigure(a.ink,a.at,a.lift, a.species==Species.Bird && a.lift>10 ? 160 : 0);
            }
        }

        private void UpdateWildLights(float time)
        {
            int count=0;
            for(int i=0;i<stones.Count;i++)
            {
                if(stones[i].phase!=StonePhase.Charged) continue;
                var p=wildMap.sites[i].Point;
                if(!OutsideView(p,42)) wildLights[count++]=new Vector4(p.x,p.y-2,30,.72f+.12f*Mathf.Sin(time*3+i));
            }
            foreach(var a in fauna)
            {
                if(count==wildLights.Length) break;
                if(a.species!=Species.Firefly || OutsideView(a.at,15)) continue;
                wildLights[count++]=new Vector4(a.at.x,a.at.y,14,-a.fade*(.56f+.34f*Mathf.Sin(time*4+a.phase)));
            }
            Shader.SetGlobalVectorArray(WildLightsId,wildLights);
            Shader.SetGlobalInteger(WildCountId,count);
        }
    }
}
