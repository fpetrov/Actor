using System.Collections.Generic;
using UnityEngine;

namespace Actor.Presentation.FordOrbit
{
    // Everything is laid out in meters on the ground. A wall decoration is drawn in the
    // local space of its wall. There are no camera-dependent copies to keep in register.
    public static class FordOrbitBuildings
    {
        private enum Paint { Logs, Lime, Stone, Slate, Oak, Clay, Brick, Iron, Straw, Ash, Swan, Amber, Madder, Woad, Endgrain, Tar, DoorPanel, Shutter, Peg, Planter, Blossoms, CutBeam, Awning, MealSack, Coping }
        private static Vector3 P(float x,float y,float z) => new(x,y,z);
        private static Quaternion Yaw(float angle) => Quaternion.Euler(0,angle,0);

        private sealed class Workshop
        {
            public readonly FordOrbitWorld world;
            public readonly Material ink;
            public readonly List<Mesh> drawings = new();

            public Workshop(FordOrbitWorld world)
            {
                this.world = world;
                ink = new Material(Resources.Load<Shader>("FordOrbit/WorkshopInk"));
                ink.name = "Village carpenter's paint";
                ink.mainTexture = Resources.Load<Texture2D>("FordOrbit/Workshop");
                ink.mainTexture.filterMode = FilterMode.Point;
                var objects = world.Root.gameObject.AddComponent<FordOrbitWorkshopAssets>();
                objects.material = ink;
                objects.meshes = drawings;
            }

            public Transform Site(string name, float x, float z, float yaw = 0)
            {
                var site = new GameObject(name).transform;
                site.SetParent(world.Root,false);
                site.position = P(x,world.Surface(x,z),z);
                site.rotation = Yaw(yaw);
                return site;
            }

            public void Solid(Transform site, string name, Vector3 local, Vector3 size, float yaw = 0)
            {
                world.PlaceSolidBox(name,site.TransformPoint(local),size,site.eulerAngles.y+yaw);
            }
        }

        // Indexed surfaces split at hard edges so the sloping roof and the thickness of its
        // eaves catch different light. Every box, ring, gable and roof edge closes in 3D.
        private sealed class Ink
        {
            private readonly Workshop shop;
            private readonly Transform group;
            private readonly List<Vector3> pos = new(), normals = new();
            private readonly List<Vector2> uv = new();
            private readonly List<Vector4> paints = new();
            public float eaveHeight;
            private readonly List<Color32> tones = new();
            private readonly List<int> indices = new();
            private const float TileRepeatsPerMetre = .594f;

            public Ink(Workshop shop, Transform site, string name, Vector3 local = default, float yaw = 0)
            {
                this.shop=shop;
                group=new GameObject(name).transform;
                group.SetParent(site,false);
                group.localPosition=local;
                group.localRotation=Yaw(yaw);
            }

            private void Vertex(Vector3 p, Vector3 facing, Vector2 tex, Paint paint, byte tone)
            {
                pos.Add(p);normals.Add(facing);uv.Add(tex);
                paints.Add(new Vector4((int)paint,paint==Paint.Amber ? 1 : 0,eaveHeight,0));
                tones.Add(new Color32(tone,tone,tone,255));
            }

            public void Face(Vector3 a, Vector3 b, Vector3 c, Vector3 d, Vector3 normal, Paint tile, byte tone = 255, bool whole = false, Vector2? from = null, Vector2? span = null)
            {
                int n=pos.Count;
                Vector2 ext = whole ? new Vector2(.9998f,.9998f) : new Vector2(Vector3.Distance(a,b),Vector3.Distance(a,d))*TileRepeatsPerMetre;
                Vector2 start=from??Vector2.zero;
                ext=span??ext;
                Vertex(a,normal,start,tile,tone);
                Vertex(b,normal,start+new Vector2(ext.x,0),tile,tone);
                Vertex(c,normal,start+ext,tile,tone);
                Vertex(d,normal,start+new Vector2(0,ext.y),tile,tone);
                if(Vector3.Dot(Vector3.Cross(b-a,c-a),normal)>=0)
                    indices.AddRange(new[]{n,n+1,n+2, n,n+2,n+3});
                else indices.AddRange(new[]{n,n+2,n+1, n,n+3,n+2});
            }

            public void Tri(Vector3 a,Vector3 b,Vector3 c,Vector3 outward,Paint tile)
            {
                var n=pos.Count;
                Vertex(a,outward,Vector2.zero,tile,255);
                Vertex(b,outward,new Vector2(Vector3.Distance(a,b)*TileRepeatsPerMetre,0),tile,255);
                Vertex(c,outward,new Vector2(Vector3.Distance(a,b)*TileRepeatsPerMetre*.5f,(c.y-a.y)*TileRepeatsPerMetre),tile,255);
                indices.Add(n);
                if(Vector3.Dot(Vector3.Cross(b-a,c-a),outward)>0) { indices.Add(n+1); indices.Add(n+2); }
                else { indices.Add(n+2);indices.Add(n+1); }
            }

            public void Box(Vector3 center, Vector3 size, Paint paint, byte tone=255, Quaternion? basis=null)
            {
                var rot=basis??Quaternion.identity;
                Vector3 x=rot*Vector3.right*size.x*.5f, y=rot*Vector3.up*size.y*.5f, z=rot*Vector3.forward*size.z*.5f;
                void Side(Vector3 offset,Vector3 span,Vector3 rise,Vector3 normal)
                {
                    Vector3 pivot=center+offset;
                    Face(pivot-span-rise,pivot+span-rise,pivot+span+rise,pivot-span+rise,normal,paint,tone,paint==Paint.Amber);
                }
                Side(-z,x,y,rot*Vector3.back);Side(z,-x,y,rot*Vector3.forward);
                Side(-x,-z,y,rot*Vector3.left);Side(x,z,y,rot*Vector3.right);
                Side(y,x,z,rot*Vector3.up);Side(-y,x,-z,rot*Vector3.down);
            }

            public void Beam(Vector3 a, Vector3 b, float width, Paint paint=Paint.Oak, float depth=0, byte tone=255)
            {
                Box((a+b)*.5f,P(width,Vector3.Distance(a,b),depth>0?depth:width),paint,tone,Quaternion.FromToRotation(Vector3.up,b-a));
            }

            // An annular prism also makes the inside surface of the well and the cart tyres.
            public void Ring(Vector3 centre,float radius,float inner,float height,int sides,Paint tile,Quaternion? basis=null,byte tone=255)
            {
                var rot=basis??Quaternion.identity;
                var up=rot*Vector3.up;
                var upper=centre+up*height*.5f;var lower=centre-up*height*.5f;
                // Wrap the painted staves (or the well's stone courses) around the barrel.
                // An integer repeat closes the mortar line at the final facet.
                float repeats=Mathf.Max(1,Mathf.Round(2*Mathf.PI*radius*TileRepeatsPerMetre));
                Vector2 width=new Vector2(repeats/sides,height*TileRepeatsPerMetre);
                for(int i=0;i<sides;i++)
                {
                    Vector3 Radial(int j) { var t=j*2*Mathf.PI/sides;return rot*P(Mathf.Cos(t),0,Mathf.Sin(t)); }
                    var a=Radial(i);var b=Radial(i+1);var n=(a+b).normalized;
                    Face(lower+a*radius,lower+b*radius,upper+b*radius,upper+a*radius,n,tile,tone,false,new Vector2(i*width.x,0),width);
                    if(inner>0)
                    {
                        Face(lower+b*inner,lower+a*inner,upper+a*inner,upper+b*inner,-n,tile,tone);
                        Face(upper+a*inner,upper+b*inner,upper+b*radius,upper+a*radius,up,tile,tone);
                        Face(lower+b*inner,lower+a*inner,lower+a*radius,lower+b*radius,-up,tile,tone);
                    }
                    else
                    {
                        Cap(upper, a, b, up);
                        Cap(lower, b, a, -up);
                    }
                }

                void Cap(Vector3 hub, Vector3 a, Vector3 b, Vector3 outward)
                {
                    int n = pos.Count;
                    Vector2 Tex(Vector3 direction)
                    {
                        Vector3 local = Quaternion.Inverse(rot) * direction;
                        return new Vector2(.5f + .499f * local.x, .5f + .499f * local.z);
                    }
                    Vertex(hub, outward, new Vector2(.5f,.5f), tile, tone);
                    Vertex(hub + a*radius, outward, Tex(a), tile, tone);
                    Vertex(hub + b*radius, outward, Tex(b), tile, tone);
                    indices.Add(n);
                    if (Vector3.Dot(Vector3.Cross(a,b),outward)>0) { indices.Add(n+1); indices.Add(n+2); }
                    else { indices.Add(n+2); indices.Add(n+1); }
                }
            }

            public void Finish()
            {
                var mesh = new Mesh { name=group.name+" joinery" };
                mesh.SetVertices(pos);mesh.SetNormals(normals);mesh.SetUVs(0,uv);mesh.SetUVs(1,paints);mesh.SetColors(tones);
                mesh.SetTriangles(indices,0,true);
                group.gameObject.AddComponent<MeshFilter>().sharedMesh=mesh;
                group.gameObject.AddComponent<MeshRenderer>().sharedMaterial=shop.ink;
                shop.drawings.Add(mesh);
            }
        }

        public static void Populate(FordOrbitWorld world)
        {
            var shop=new Workshop(world);
            House(shop,true);
            House(shop,false);
            Shelter(shop);
            Well(shop);
            Wagon(shop);
            Fence(shop,"Inn yard fence",-6.45f,4.70f,new[]{P(0,0,0),P(0,0,1.32f),P(1.15f,0,1.50f),P(2.3f,0,1.50f),P(3.45f,0,1.50f)});
            Fence(shop,"Coppice fence",-7.1f,-3.2f,new[]{P(0,0,0),P(-.18f,0,-1.25f),P(-.30f,0,-2.5f),P(.65f,0,-3.0f),P(1.8f,0,-3.0f)});
        }

        private static void Roof(Ink m,float w,float d,float eave,float peak, Paint roof)
        {
            float x=w*.5f,z=d*.5f;
            int bays=Mathf.Max(3,Mathf.RoundToInt(w/.43f));
            Vector3 Timberline(int joint,int side)
            {
                float t=joint/(float)bays;
                float sag=Mathf.Sin(Mathf.PI*t);
                // The same notched ridge is shared by both pitches, even at the end grain.
                if(side==0) return P(-x+w*t,peak-.042f*sag,0);
                float lip=.019f*Mathf.Sin(joint*2.83f+side);
                return P(-x+w*t,eave-.055f*sag+lip,side*(z+lip));
            }
            float roofWidth=Mathf.Min(.9998f,w/3.9f);
            float roofRise=Mathf.Min(.9998f,Mathf.Sqrt(z*z+(peak-eave)*(peak-eave))/2.09f);
            Vector3 under=Vector3.down*.095f;
            foreach(int side in new[]{-1,1})
            {
                Vector3 normal=P(0,z,side*(peak-eave)).normalized;
                for(int bay=0;bay<bays;bay++)
                {
                    Vector3 a=Timberline(bay,side),b=Timberline(bay+1,side);
                    Vector3 c=Timberline(bay+1,0),v=Timberline(bay,0);
                    m.Face(a,b,c,v,normal,roof,255,false,
                        new Vector2(roofWidth*bay/bays,0),new Vector2(roofWidth/bays,roofRise));
                    m.Face(a+under,b+under,c+under,v+under,-normal,Paint.Tar);
                    m.Face(a+under,b+under,b,a,P(0,0,side),Paint.Tar);
                    if(bay==0) m.Face(v+under,a+under,a,v,Vector3.left,Paint.CutBeam);
                    if(bay==bays-1) m.Face(b+under,c+under,c,b,Vector3.right,Paint.CutBeam);
                    if(side>0)
                    {
                        float ridge=Mathf.Min(.095f,w*.057f);
                        m.Beam(v+P(0,.007f,0),c+P(0,.007f,0),ridge,
                            roof==Paint.Straw?Paint.CutBeam:Paint.Tar,ridge*1.2f);
                    }
                }
            }
        }

        private static void Gables(Ink m,float w,float d,float eave,float peak)
        {
            foreach(int side in new[]{-1,1})
            {
                float x=side*w*.5f;var a=P(x,eave,-d*.5f);var b=P(x,eave,d*.5f);var c=P(x,peak,0);
                m.Tri(a,b,c,Vector3.right*side,Paint.Lime);
                // The rafters sit under the roof skin, even at the ridge. Keeping them a
                // timber's breadth below the tiles avoids dark sticks poking through.
                Vector3 setback=Vector3.down*.105f;
                m.Beam(a+setback,c+setback,.10f);m.Beam(b+setback,c+setback,.10f);
                var middle=P(x,eave,0); m.Beam(middle,c+setback,.10f);
                m.Beam(P(x,eave,-d*.29f),P(x,eave+(peak-eave)*.55f,0),.082f);
                m.Beam(P(x,eave,d*.29f),P(x,eave+(peak-eave)*.55f,0),.082f);
            }
        }

        private static void House(Workshop shop,bool inn)
        {
            string label=inn?"Inn":"Dyer";
            float w=inn?3.6f:2.9f, d=inn?2.7f:2.25f, e=inn?1.89f:1.68f, peak=inn?3.35f:2.86f;
            var site=shop.Site(inn?"Wayfarers Inn":"Dyers House",inn?-3.8f:4.6f,inn?3.9f:3.2f,inn?0:10);
            shop.Solid(site,label+" footprint",P(0,.84f,0),P(w,1.8f,d));
            var timber=new Ink(shop,site,label+" frame") { eaveHeight=e };
            timber.Box(P(0,.10f,0),P(w+.08f,.32f,d+.08f),Paint.Stone);
            timber.Box(P(0,(e+.21f)*.5f,0),P(w,e-.21f,d),inn?Paint.Logs:Paint.Lime);
            foreach(int side in new[]{-1,1})
            {
                timber.Beam(P(side*w/2,.18f,-d/2),P(side*w/2,e+.035f,-d/2),.145f);
                timber.Beam(P(side*w/2,.18f,d/2),P(side*w/2,e+.035f,d/2),.145f);
                foreach(float y in new[]{.285f,e-.02f})
                {
                    timber.Beam(P(-w/2-.05f,y,side*d/2),P(w/2+.05f,y,side*d/2),.132f);
                    timber.Beam(P(side*w/2,y,-d/2-.05f),P(side*w/2,y,d/2+.05f),.132f);
                }
                if(!inn)
                {
                    timber.Beam(P(side*w/2,.29f,-d*.45f),P(side*w/2,e-.03f,-d*.12f),.095f);
                    timber.Beam(P(side*w/2,.29f,d*.45f),P(side*w/2,e-.03f,d*.12f),.095f);
                }
            }
            // Joints and corbels under the projecting eave give the roof a readable weight.
            foreach(int side in new[]{-1,1})
            {
                for(int i=0;i<5;i++)
                {
                    float x=(i/4f-.5f)*(w-.19f);
                    float z=side*(d/2+.065f);
                    timber.Box(P(x,e-.095f,z),P(.14f,.18f,.17f),Paint.CutBeam);
                    timber.Box(P(x,e-.057f,z+side*.047f),P(.18f,.12f,.15f),Paint.Peg);
                }
            }
            timber.Box(P(0,e+.025f,0),P(w,.148f,d),Paint.Tar,225);
            Gables(timber,w,d,e+.094f,peak+.016f);timber.Finish();
            var tiles=new Ink(shop,site,label+" roof");Roof(tiles,w+.48f,d+.48f,e-.06f,peak+.06f,inn?Paint.Slate:Paint.Clay);tiles.Finish();
            float doorX=inn?-.35f:.47f;
            Door(shop,site,label+" door",P(doorX,0,-d/2-.012f),0);
            Window(shop,site,label+" street window",P(inn?1.06f:-.66f,.75f,-d/2-.012f),0,inn);
            Window(shop,site,label+" east window",P(w/2+.012f,.73f,-.08f),-90,true);
            Window(shop,site,label+" west window",P(-w/2-.012f,.74f,.07f),90,inn);
            Window(shop,site,label+" rear shutter",P(inn?-.95f:-.59f,.78f,d/2+.012f),180,false);
            Window(shop,site,label+" back window",P(inn?.93f:.60f,.81f,d/2+.012f),180,true);
            Chimney(shop,site,label+" chimney",inn?P(-1.04f,0,.50f):P(.80f,0,.42f),inn?4:3.43f);
            Lamp(shop,site,label+" entry lamp",P(doorX+(inn?.52f:-.53f),1.64f,-d/2-.015f));
            if(inn)
            {
                Window(shop,site,"Inn serving hatch",P(-1.15f,.88f,-d/2-.012f),0,true,.82f);
                BreadShelf(shop,site,P(-1.15f,.67f,-d/2));
                Sign(shop,site,P(-1.40f,1.88f,-d/2));
                var dormer=new Ink(shop,site,"Inn dormer",P(.50f,1.99f,-.91f),90);
                dormer.Box(P(.09f,.26f,0),P(.77f,.52f,.68f),Paint.Oak);
                Gables(dormer,.95f,.68f,.52f,.88f);Roof(dormer,1.04f,.83f,.54f,.94f,Paint.Slate);dormer.Finish();
                Window(shop,site,"Dormer oculus",P(.50f,2.07f,-1.40f),0,true,.56f);
                FlowerBox(shop,site,P(1.06f,.38f,-d/2-.02f));
                Delivery(shop,site);
                Barrel(shop,site,"Inn ale cask",P(1.63f,0,-d/2-.40f),.25f,.63f);
            }
            else
            {
                DyersPorch(shop,site,P(doorX,0,-d/2));
                Window(shop,site,"Dyer herb shutter",P(1.17f,.78f,-d/2-.012f),0,false,.65f);
                DyersAwning(shop,site,P(-.68f,1.48f,-d/2-.02f));
                DryingRack(shop,site,P(-1.25f,0,-d/2-.48f));
                Barrel(shop,site,"Dye vat",P(-w/2-.37f,0,.34f),.32f,.57f);
            }
        }

        private static void BreadShelf(Workshop shop, Transform site, Vector3 at)
        {
            // A shallow serving shelf clears the two grain sacks on the ground beneath it.
            var m = new Ink(shop, site, "Inn bread counter", at);
            m.Box(P(0,0,-.18f), P(.79f,.07f,.34f), Paint.CutBeam);
            m.Box(P(0,.082f,-.33f), P(.74f,.13f,.055f), Paint.Planter);
            foreach (float side in new[]{-1f,1f})
            {
                m.Box(P(side*.356f,.08f,-.18f), P(.05f,.13f,.27f), Paint.Planter);
                m.Beam(P(side*.25f,-.20f,-.03f),P(side*.25f,-.04f,-.28f),.068f,Paint.Oak);
            }
            for (int i=0;i<4;i++)
            {
                Vector3 bun=P((i-1.5f)*.166f,.12f,-.19f+.042f*Mathf.Sin(i*4));
                m.Ring(bun,.102f,0,.105f,9,Paint.Straw);
                m.Ring(bun+Vector3.up*.069f,.072f,0,.041f,9,Paint.Straw);
            }
            m.Finish();
        }

        private static void DyersPorch(Workshop shop, Transform site, Vector3 jamb)
        {
            var m = new Ink(shop,site,"Dyer entrance hood",jamb);
            var ridgeFront=P(0,2.075f,-.64f);
            var ridgeBack=P(0,2.15f,.16f);
            var drop=Vector3.down*.074f;
            foreach(float side in new[]{-1f,1f})
            {
                Vector3 front=P(side*.57f,1.56f,-.64f), back=P(side*.57f,1.66f,.16f);
                Vector3 normal=P(side*.67f,.74f,-.09f).normalized;
                m.Face(front,back,ridgeBack,ridgeFront,normal,Paint.Slate,255,true);
                m.Face(front+drop,ridgeFront+drop,ridgeBack+drop,back+drop,-normal,Paint.Tar);
                m.Face(front+drop,back+drop,back,front,Vector3.right*side,Paint.CutBeam);
                m.Face(front,ridgeFront,ridgeFront+drop,front+drop,Vector3.back,Paint.CutBeam);
                m.Beam(front+drop,ridgeFront+drop,.08f,Paint.Ash);
                m.Beam(P(side*.39f,1.26f,-.04f),P(side*.39f,1.59f,-.54f),.088f,Paint.Oak);
            }
            m.Beam(ridgeFront,ridgeBack,.075f,Paint.Tar);
            m.Finish();
        }

        private static void Door(Workshop shop,Transform site,string name,Vector3 at,float yaw)
        {
            var m=new Ink(shop,site,name,at,yaw);
            m.Box(P(0,.79f,-.025f),P(.80f,1.54f,.07f),Paint.Tar);
            m.Box(P(0,.80f,-.070f),P(.62f,1.40f,.06f),Paint.Oak);
            foreach(float x in new[]{-.37f,.37f}) m.Box(P(x,.78f,-.09f),P(.085f,1.52f,.12f),Paint.Ash,221);
            m.Box(P(0,1.57f,-.095f),P(.91f,.135f,.15f),Paint.Logs);
            m.Face(P(-.31f,.10f,-.105f),P(.31f,.10f,-.105f),P(.31f,1.50f,-.105f),
                P(-.31f,1.50f,-.105f),Vector3.back,Paint.DoorPanel,255,true);
            // A small iron ring projects from the knocker painted into the door itself.
            m.Ring(P(.205f,.80f,-.135f),.054f,.031f,.024f,10,Paint.Iron,Quaternion.Euler(90,0,0));
            m.Box(P(0,.068f,-.21f),P(.86f,.18f,.44f),Paint.Stone);
            m.Box(P(0,.032f,-.47f),P(.95f,.095f,.25f),Paint.Stone,229);
            m.Finish();
        }

        private static void Window(Workshop shop,Transform site,string name,Vector3 at,float yaw,bool open,float scale=1)
        {
            if(open) FordOrbitTorches.RegisterWindow(shop.world,site.TransformPoint(at+Yaw(yaw)*(P(0,.35f,-.13f)*scale)),
                site.TransformDirection(Yaw(yaw)*Vector3.back),scale);
            var m=new Ink(shop,site,name,at,yaw);
            void Block(float x,float y,float z,float w,float h,float d,Paint p, byte tone=255) =>
                m.Box(P(x,y,z)*scale,P(w,h,d)*scale,p,tone);
            Block(0,.35f,-.04f,.68f,.71f,.092f,Paint.Tar);
            if(open)
            {
                Block(0,.355f,-.098f,.51f,.52f,.055f,Paint.Amber);
                Block(0,.35f,-.146f,.045f,.59f,.06f,Paint.Oak);
                Block(0,.35f,-.149f,.56f,.047f,.06f,Paint.Oak);
                foreach(float sign in new[]{-1f,1f})
                {
                    Block(sign*.443f,.35f,-.072f,.18f,.53f,.085f,Paint.Shutter);
                    float x=sign*.443f, z=-.116f;
                    m.Face(P(x-.09f,.085f,z)*scale,P(x+.09f,.085f,z)*scale,P(x+.09f,.615f,z)*scale,
                        P(x-.09f,.615f,z)*scale,Vector3.back,Paint.Shutter,255,true);
                    Block(sign*.443f,.20f,-.124f,.17f,.039f,.03f,Paint.Iron);
                }
            }
            else
            {
                Block(0,.35f,-.104f,.52f,.54f,.075f,Paint.Oak,231);
                m.Beam(P(-.19f,.15f,-.158f)*scale,P(.19f,.55f,-.158f)*scale,.066f*scale,Paint.Ash);
                Block(0,.17f,-.143f,.52f,.049f,.052f,Paint.Iron);
            }
            foreach(float sign in new[]{-1f,1f}) Block(sign*.29f,.35f,-.14f,.055f,.62f,.066f,Paint.Ash,221);
            Block(0,.68f,-.117f,.71f,.081f,.16f,Paint.Logs);
            Block(0,.035f,-.148f,.77f,.071f,.23f,Paint.Ash);
            m.Finish();
        }

        private static void FlowerBox(Workshop shop,Transform site,Vector3 at)
        {
            var m=new Ink(shop,site,"Inn window garden",at);
            m.Box(P(0,.12f,-.14f),P(.79f,.24f,.25f),Paint.Planter);
            m.Box(P(0,.21f,-.15f),P(.83f,.066f,.30f),Paint.CutBeam);
            m.Box(P(0,.245f,-.15f),P(.73f,.018f,.22f),Paint.Tar);
            // Several little clumps of the herbalist's flowers grow in the same physical trough.
            // Crossing the leaf clusters keeps the stems visible at the side and rear views.
            for(int i=0;i<3;i++)
            {
                float x=(i-1)*.23f, z=-.16f+.023f*Mathf.Sin(i*4f);
                float height=i==1?.30f:.235f;
                void Leaves(Vector3 span,float rise)
                {
                    Vector3 root=P(x,.24f,z);
                    m.Face(root-span,root+span,root+span+Vector3.up*rise,root-span+Vector3.up*rise,
                        Vector3.Cross(span,Vector3.up).normalized,Paint.Blossoms,255,true);
                }
                Leaves(P(.145f,0,.035f*(i-1)),height);
                Leaves(P(.045f,0,.105f),height*.82f);
            }
            m.Finish();
        }

        private static void DyersAwning(Workshop shop,Transform site,Vector3 at)
        {
            var m=new Ink(shop,site,"Dyer's woad awning",at);
            // Woad cloth hung from the lintel. The scalloped edge sits above the rack of skeins.
            const float width=1.09f;
            for(int i=0;i<5;i++)
            {
                float u=i/5f, v=(i+1)/5f, x=(u-.5f)*width, next=(v-.5f)*width;
                Vector3 a=P(x,-.13f,-.40f), b=P(next,-.13f,-.40f);
                Vector3 c=P(next,.10f,-.015f), d=P(x,.10f,-.015f);
                m.Face(a,b,c,d,P(0,.85f,-.51f),Paint.Awning,255,false,new Vector2(u,0),new Vector2(.19998f,.9998f));
                Vector3 hem=P(0,-.060f,0);
                m.Face(a+hem,b+hem,b,a,Vector3.back,Paint.Woad);
                m.Tri(a+hem,b+hem,(a+b)*.5f+P(0,-.11f,0),Vector3.back,Paint.Woad);
            }
            foreach(float x in new[]{-.54f,.54f})
                m.Beam(P(x,-.25f,-.018f),P(x,-.14f,-.39f),.032f,Paint.Iron);
            m.Finish();
        }

        private static void Chimney(Workshop shop,Transform site,string name,Vector3 at,float top)
        {
            var m=new Ink(shop,site,name,at);
            m.Box(P(0,(top+1.58f)*.5f,0),P(.43f,top-1.58f,.47f),Paint.Brick);
            m.Box(P(0,top-.24f,0),P(.46f,.065f,.51f),Paint.Stone,218);
            m.Box(P(0,top-.087f,0),P(.54f,.115f,.57f),Paint.Brick,241);
            foreach(float sign in new[]{-1f,1f})
            {
                m.Box(P(sign*.209f,top,0),P(.103f,.085f,.56f),Paint.Stone);
                m.Box(P(0,top,sign*.222f),P(.32f,.087f,.117f),Paint.Stone);
            }
            m.Box(P(0,top-.006f,0),P(.32f,.02f,.343f),Paint.Tar,139);m.Finish();
        }

        private static void Lamp(Workshop shop,Transform site,string name,Vector3 at)
        {
            FordOrbitTorches.RegisterLamp(shop.world,site.TransformPoint(at+P(0,-.29f,-.22f)));
            var m=new Ink(shop,site,name,at);
            m.Box(P(0,0,-.11f),P(.053f,.058f,.27f),Paint.Iron);
            m.Beam(P(0,-.13f,-.018f),P(0,0,-.22f),.034f,Paint.Iron);
            m.Beam(P(0,0,-.22f),P(0,-.143f,-.22f),.029f,Paint.Iron);
            m.Box(P(0,-.29f,-.22f),P(.135f,.185f,.133f),Paint.Amber);
            foreach(float y in new[]{-.395f,-.187f}) m.Box(P(0,y,-.22f),P(.196f,.043f,.178f),Paint.Iron);
            foreach(float x in new[]{-.07f,.07f})
                foreach(float z in new[]{-.282f,-.158f}) m.Box(P(x,-.29f,z),P(.019f,.21f,.019f),Paint.Iron);
            m.Finish();
        }

        private static void Sign(Workshop shop,Transform site,Vector3 at)
        {
            // The painted goose lives on both sides of the same hanging board.
            var m=new Ink(shop,site,"Inn sign",at);
            m.Beam(P(0,0,-.015f),P(0,0,-.74f),.079f,Paint.Iron);
            m.Beam(P(0,-.28f,-.005f),P(0,-.02f,-.40f),.052f,Paint.Oak);
            foreach(float z in new[]{-.33f,-.64f}) m.Beam(P(0,-.025f,z),P(0,-.20f,z),.034f,Paint.Iron);
            m.Box(P(0,-.43f,-.49f),P(.085f,.49f,.51f),Paint.Oak);
            foreach(int side in new[]{-1,1})
            {
                float x=side*.046f, z1=-.49f-side*.235f,z2=-.49f+side*.235f;
                m.Face(P(x,-.655f,z1),P(x,-.655f,z2),P(x,-.21f,z2),P(x,-.21f,z1),Vector3.right*side,Paint.Swan,255,true);
            }
            m.Finish();
        }

        private static void Barrel(Workshop shop,Transform site,string name,Vector3 at,float r,float h)
        {
            var m=new Ink(shop,site,name,at);
            m.Ring(P(0,h*.50f,0),r,0,h*.70f,12,Paint.Oak);
            m.Ring(P(0,h*.085f,0),r*.91f,0,h*.17f,12,Paint.Oak);
            m.Ring(P(0,h*.92f,0),r*.91f,0,h*.16f,12,Paint.Logs);
            foreach(float y in new[]{.22f,.74f}) m.Ring(P(0,h*y,0),r+.009f,r-.04f,.042f,12,Paint.Iron);
            m.Finish();
            shop.Solid(site,name+" footprint",at+Vector3.up*h*.5f,P(r*1.65f,h,r*1.65f));
        }

        private static void Delivery(Workshop shop,Transform site)
        {
            var sacks=new Ink(shop,site,"Inn grain delivery",P(-1.26f,0,-1.74f));
            void Bag(Vector3 centre,float width,float h,float yaw)
            {
                var turn=Yaw(yaw);
                // Bowed sackcloth gathers below the binding and opens again into a folded neck.
                float[] heights={0,.14f,.48f,.77f,.90f,.97f,1};
                float[] radii={.77f,.97f,1,.79f,.27f,.24f,.38f};
                Vector3 Point(int row,int i)
                {
                    float t=i*Mathf.PI/5;
                    float wobble=1+.055f*Mathf.Sin(t*3+.8f);
                    float rr=width*radii[row]*wobble;
                    float lift=row==heights.Length-1 ? .035f*Mathf.Sin(t*2) : 0;
                    return centre+turn*P(rr*Mathf.Cos(t)+heights[row]*.033f,heights[row]*h+lift,rr*.70f*Mathf.Sin(t));
                }
                for(int row=0;row<heights.Length-1;row++)
                    for(int i=0;i<10;i++)
                    {
                        Vector3 a=Point(row,i),b=Point(row,i+1),c=Point(row+1,i+1),d=Point(row+1,i);
                        var normal=Vector3.Cross(d-a,b-a).normalized;
                        if(row<=3)
                        {
                            // Two faces of the sack carry the miller's wheat stamp around its girth.
                            Vector2 uv=new(i*.2f,heights[row]);
                            sacks.Face(a,b,c,d,normal,Paint.MealSack,(byte)(234+(i*7)%20),false,
                                uv,new Vector2(.2f,heights[row+1]-heights[row]));
                        }
                        else sacks.Face(a,b,c,d,normal,row==4?Paint.Straw:Paint.Lime);
                        if(row==0) sacks.Tri(a,b,centre,Vector3.down,Paint.Lime);
                        if(row==heights.Length-2)
                            sacks.Tri(c,d,centre+P(.033f,h-.03f,0),Vector3.up,Paint.Lime);
                    }

            }
            Bag(P(-.12f,0,.06f),.255f,.62f,-13);
            Bag(P(.16f,0,-.13f),.202f,.45f,20);
            sacks.Finish();
            shop.Solid(site,"Grain sacks",P(-1.25f,.24f,-1.77f),P(.67f,.51f,.44f));

            var pile=new Ink(shop,site,"Inn wood cradle",P(2.03f,0,.60f));
            var axis=Quaternion.Euler(90,0,0);
            for(int i=0;i<5;i++)
            {
                float x=(i<3? i-1:i-3.5f)*.19f, y=i<3?.15f:.31f;
                float z=.028f*Mathf.Sin(11*i);
                pile.Ring(P(x,y,z),.098f,0,.83f,8,Paint.Tar,axis);
                pile.Ring(P(x,y,z-.423f),.093f,0,.014f,8,Paint.Endgrain,axis);
                pile.Ring(P(x,y,z+.423f),.093f,0,.014f,8,Paint.Endgrain,axis);
            }
            foreach(float z in new[]{-.26f,.27f})
            {
                pile.Beam(P(-.34f,.052f,z),P(.36f,.052f,z),.084f,Paint.Oak);
                pile.Beam(P(.32f,.045f,z),P(.37f,.44f,z),.066f,Paint.Oak);
            }
            pile.Finish();
            shop.Solid(site,"Split wood",P(2.05f,.22f,.60f),P(.64f,.48f,.89f));
        }

        private static void DryingRack(Workshop shop,Transform site,Vector3 at)
        {
            var m=new Ink(shop,site,"Dyer skeins",at);
            foreach(float x in new[]{-.39f,.39f}) m.Beam(P(x,0,.03f),P(x,1.21f,0),.074f);
            m.Beam(P(-.46f,1.19f,0),P(.46f,1.19f,0),.084f);
            foreach(var stripe in new[]{(-.23f,Paint.Madder),(.035f,Paint.Woad),(.23f,Paint.Madder)})
            {
                float x=stripe.Item1;
                var tile=stripe.Item2;
                m.Box(P(x,.89f,-.06f), P(.16f,.55f,.072f),tile);
                m.Box(P(x,.98f,.036f),P(.16f,.40f,.058f),tile,225);
                m.Box(P(x,1.155f,-.008f),P(.16f,.08f,.14f),tile);
            }
            m.Finish();
            shop.Solid(site,"Drying frame",at+P(0,.5f,0),P(.85f,1,.17f));
        }

        private static void Shelter(Workshop shop)
        {
            var site=shop.Site("Woodcutters Shed",-4.7f,-4.5f,180);
            var m=new Ink(shop,site,"Shed posts and split logs");
            foreach(float x in new[]{-1.15f,1.15f})
                foreach(float z in new[]{-.78f,.78f})
                {
                    m.Beam(P(x,0,z),P(x,1.58f,z),.144f);
                    m.Box(P(x,.1f,z),P(.20f,.21f,.20f),Paint.Stone);
                }
            m.Box(P(0,.71f,.80f),P(2.4f,1.47f,.12f),Paint.Logs);
            m.Box(P(-1.15f,.58f,0),P(.11f,1.17f,1.56f),Paint.Logs);
            m.Beam(P(-1.15f,1.5f,-.78f),P(1.15f,1.5f,-.78f),.14f);
            foreach(float x in new[]{-1.15f,1.15f})
            {
                m.Beam(P(x,1.04f,-.78f),P(x*.64f,1.50f,-.78f),.10f);
                m.Beam(P(x,1.05f,-.78f),P(x,1.52f,-.28f),.085f);
            }
            Roof(m,2.76f,2.08f,1.57f,2.16f,Paint.Straw);
            var axis=Quaternion.Euler(90,0,0);
            for(int row=0;row<4;row++)
                for(int col=0;col<5-row;col++)
                {
                    float x=-.94f+row*.105f+col*.224f,y=.12f+row*.193f;
                    float z=-.11f+.034f*Mathf.Sin(row*3+col*5);
                    m.Ring(P(x,y,z),.113f,0,1.03f,9,Paint.Oak,axis);
                    m.Ring(P(x,y,z-.521f),.104f,0,.012f,9,Paint.Endgrain,axis);
                }
            // The open work bay in the original Carpentry drawing: slab bench, a chest
            // under its front rail, block plane, and the wide saw hung from two pegs.
            m.Box(P(.58f,.54f,-.34f),P(.98f,.135f,.51f),Paint.DoorPanel);
            foreach (float x in new[]{.16f,.99f})
                foreach (float z in new[]{-.52f,-.15f})
                    m.Box(P(x,.255f,z),P(.095f,.51f,.093f),Paint.Peg);
            m.Box(P(.56f,.40f,-.53f),P(.90f,.105f,.080f),Paint.Planter);
            m.Box(P(.67f,.17f,-.27f),P(.44f,.29f,.34f),Paint.Shutter);
            m.Box(P(.64f,.639f,-.36f),P(.28f,.072f,.12f),Paint.CutBeam);
            m.Beam(P(.70f,.64f,-.36f),P(.80f,.73f,-.36f),.06f,Paint.CutBeam);
            foreach (float x in new[]{.28f,.87f})
                m.Beam(P(x,1.50f,-.78f),P(x,1.12f,-.78f),.031f,Paint.Ash);
            m.Box(P(.53f,1.08f,-.78f),P(.60f,.135f,.039f),Paint.Iron);
            m.Box(P(.89f,1.10f,-.78f),P(.15f,.12f,.058f),Paint.Madder);
            for (int i=0;i<6;i++)
            {
                float x=.23f+.094f*i;
                m.Tri(P(x,1.016f,-.801f),P(x+.09f,1.016f,-.801f),P(x+.065f,.978f,-.801f),Vector3.back,Paint.Iron);
            }
            m.Finish();
            shop.Solid(site,"Shed back wall",P(0,.72f,.8f),P(2.4f,1.5f,.13f));
            shop.Solid(site,"Shed wood pile",P(-.56f,.43f,0),P(1.31f,.94f,1.68f));
            shop.Solid(site,"Carpenter's bench",P(.58f,.30f,-.34f),P(.98f,.61f,.51f));
            foreach(float z in new[]{-.78f,.78f}) shop.Solid(site,"Shed oak post",P(1.15f,.74f,z),P(.17f,1.5f,.17f));
        }

        private static void Well(Workshop shop)
        {
            var site=shop.Site("Ford Well",2.3f,-2.6f);
            var m=new Ink(shop,site,"Well curb and windlass");
            m.Ring(P(0,.27f,0),.59f,.405f,.60f,14,Paint.Stone);
            // The mortar beds under the separate capping stones close the round opening.
            m.Ring(P(0,.554f,0),.625f,.395f,.10f,13,Paint.Tar);
            const int stones=13;
            for(int i=0;i<stones;i++)
            {
                float start=(i+.027f)*2*Mathf.PI/stones, end=(i+.973f)*2*Mathf.PI/stones;
                float cap=.639f+.01f*Mathf.Sin(i*2.47f);
                Vector3 a=P(Mathf.Cos(start),0,Mathf.Sin(start)), b=P(Mathf.Cos(end),0,Mathf.Sin(end));
                Vector3 height=Vector3.up*cap, bed=Vector3.up*.553f;
                Vector3 outerA=a*.641f,outerB=b*.641f,innerA=a*.385f,innerB=b*.385f;
                byte tone=(byte)(232+i*17%24);
                m.Face(height+outerA,height+outerB,height+innerB,height+innerA,Vector3.up,Paint.Coping,tone,true);
                m.Face(bed+outerA,bed+outerB,height+outerB,height+outerA,(a+b).normalized,Paint.Coping,tone,true);
                m.Face(bed+innerB,bed+innerA,height+innerA,height+innerB,-(a+b).normalized,Paint.Coping,214,true);
                m.Face(bed+innerA,bed+outerA,height+outerA,height+innerA,Vector3.Cross(Vector3.up,a),Paint.Stone);
                m.Face(bed+outerB,bed+innerB,height+innerB,height+outerB,Vector3.Cross(b,Vector3.up),Paint.Stone);
            }
            m.Ring(P(0,.028f,0),.40f,0,.03f,14,Paint.Tar, default,154);
            foreach(float x in new[]{-.45f,.45f})
            {
                m.Beam(P(x,.34f,.01f),P(x,1.53f,0),.103f,Paint.Ash,0,223);
                m.Beam(P(x,1.19f,0),P(x,1.48f,-.28f),.062f);
            }
            var ax=Quaternion.Euler(0,0,90);
            m.Ring(P(0,1.13f,0),.072f,0,1.18f,10,Paint.Oak,ax);
            m.Ring(P(0,1.13f,0),.115f,0,.285f,12,Paint.Straw,ax);
            m.Beam(P(.61f,1.13f,0),P(.61f,.97f,.12f),.043f,Paint.Iron);
            m.Beam(P(.61f,.97f,.12f),P(.75f,.97f,.12f),.051f);
            m.Beam(P(.025f,1.15f,-.105f),P(.025f,.52f,-.105f),.031f,Paint.Straw);
            Roof(m,1.38f,.93f,1.47f,1.82f,Paint.Slate);
            m.Ring(P(.024f,.477f,-.107f),.107f,.084f,.173f,10,Paint.Oak);
            m.Finish();shop.Solid(site,"Well curb",P(0,.31f,0),P(1.03f,.65f,1.03f));
        }

        private static void Wagon(Workshop shop)
        {
            var site=shop.Site("Market Cart",5.2f,-3.3f,-26);
            var m=new Ink(shop,site,"Cart bed and wheels");
            const float axle=.41f;
            m.Box(P(0,.51f,0),P(.97f,.14f,1.58f),Paint.Oak);
            for(int i=0;i<3;i++)
            {
                float y=.62f+i*.14f;
                foreach(float x in new[]{-.48f,.48f}) m.Box(P(x,y,0),P(.069f,.118f,1.62f),Paint.Logs,(byte)(227+i*9));
                m.Box(P(0,y,.76f),P(.92f,.115f,.066f),Paint.Logs);
            }
            foreach(float x in new[]{-.46f,.46f})
            {
                foreach(float z in new[]{-.73f,.73f}) m.Beam(P(x,.47f,z),P(x,1.00f,z),.084f);
                m.Beam(P(x*.75f,.49f,.58f),P(x*.74f,.20f,-1.72f),.079f);
            }
            var ax=Quaternion.Euler(0,0,90);
            m.Ring(P(0,axle,.13f),.066f,0,1.53f,10,Paint.Iron,ax);
            foreach(float x in new[]{-.645f,.645f})
            {
                m.Ring(P(x,axle,.13f),.396f,.325f,.098f,16,Paint.Ash,ax);
                m.Ring(P(x,axle,.13f),.408f,.38f,.108f,16,Paint.Iron,ax);
                m.Ring(P(x,axle,.13f),.105f,0,.15f,10,Paint.Oak,ax);
                for(int i=0;i<8;i++)
                {
                    float t=i*Mathf.PI/4;
                    m.Beam(P(x,axle,.13f),P(x,axle+Mathf.Cos(t)*.354f,.13f+Mathf.Sin(t)*.354f),.044f,Paint.Ash);
                }
            }
            m.Box(P(-.14f,.78f,.39f),P(.47f,.43f,.50f),Paint.Oak,239);
            m.Box(P(-.14f,.81f,.12f),P(.47f,.06f,.035f),Paint.Ash);
            m.Box(P(.16f,.73f,-.24f),P(.36f,.32f,.49f),Paint.Straw);
            m.Beam(P(.16f,.885f,-.47f),P(.16f,.885f,.002f),.039f,Paint.Tar);
            m.Finish();
            shop.Solid(site,"Cart bed",P(0,.53f,0),P(1.36f,.97f,1.58f));
            foreach(float x in new[]{-.35f,.35f}) shop.Solid(site,"Cart shafts",P(x,.28f,-1.17f),P(.10f,.44f,1.04f));
        }

        private static void Fence(Workshop shop,string name,float x,float z,Vector3[] points)
        {
            var site=shop.Site(name,x,z);
            var m=new Ink(shop,site,name+" rails and posts");
            for(int i=0;i<points.Length;i++)
            {
                var p=points[i];p.y=shop.world.Surface(x+p.x,z+p.z)-site.position.y;points[i]=p;
                float top=.81f+.032f*Mathf.Sin(i*7);
                m.Beam(p-Vector3.up*.045f,p+Vector3.up*top,.129f,Paint.Oak);
                m.Ring(p+Vector3.up*top,.091f,0,.035f,8,Paint.Endgrain);
                if(i==0) continue;
                var prev=points[i-1];
                m.Beam(prev+Vector3.up*.24f,p+Vector3.up*.24f,.095f,Paint.Oak,.11f);
                m.Beam(prev+Vector3.up*.59f,p+Vector3.up*.60f,.097f,Paint.Ash,.115f,226);
                var diff=p-prev;
                float yaw=Mathf.Atan2(diff.x,diff.z)*Mathf.Rad2Deg;
                shop.Solid(site,name+" rail span",(p+prev)*.5f+Vector3.up*.37f,P(.16f,.77f,diff.magnitude+.11f),yaw);
            }
            m.Finish();
        }
    }

    public sealed class FordOrbitWorkshopAssets : MonoBehaviour
    {
        internal Material material;
        internal List<Mesh> meshes;
        private void OnDestroy()
        {
            if(meshes!=null) foreach(var mesh in meshes) if(mesh) Destroy(mesh);
            if(material) Destroy(material);
        }
    }
}
