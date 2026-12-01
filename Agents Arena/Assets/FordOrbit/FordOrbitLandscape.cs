using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace Actor.Presentation.FordOrbit
{
    public sealed class FordOrbitLandscape : MonoBehaviour
    {
        const float BridgeStart = 8.45f, BridgeEnd = 15.10f, BridgeZ = -1.5f;
        const float WaterLevel = -.378f;
        const string Paint = "FordOrbit/Landscape/";

        [Serializable] private class PlantType { public string name; public int u,v,w,h; public float root; }
        [Serializable] private class Plant { public int k; public float x,z,h; public bool mirror; }
        [Serializable] private class Meadow { public PlantType[] types; public Plant[] plants; }
        private readonly List<UnityEngine.Object> generated = new();
        private Shader ink;

        private static float StreamCentre(float z) =>
            11.82f + .95f * Mathf.Sin((z + 1.5f)*.16f) + .48f * Mathf.Sin((z + 1.5f)*.42f);

        private static float StreamWidth(float z) =>
            1.55f + .21f * Mathf.Sin((z + 1.5f)*.31f) + .10f * Mathf.Cos(z*.79f);

        private static float Shore(float x, float z) => Mathf.Abs(x - StreamCentre(z)) - StreamWidth(z);

        private static float LandHeight(float x, float z)
        {
            float hills = Mathf.SmoothStep(0,1,Mathf.InverseLerp(7,16,Mathf.Sqrt(x*x + z*z)));
            float soil = (.21f + .29f*Mathf.Sin(x*.28f+z*.075f) + .23f*Mathf.Cos(z*.34f-.3f) +
                          .22f*Mathf.Sin(x*.15f+z*.22f)) * hills;
            float bank = Mathf.SmoothStep(0,1,Mathf.InverseLerp(-.42f,.47f,Shore(x,z)));
            // Grade both bridge approaches to the sill before entering the sloping riverbank.
            float towpath = Mathf.SmoothStep(1,0,Mathf.InverseLerp(1.1f,3.4f,Mathf.Abs(z-BridgeZ))) *
                            Mathf.SmoothStep(1,0,Mathf.InverseLerp(3.15f,5.65f,Mathf.Abs(x-11.8f)));
            return Mathf.Lerp(-.72f, Mathf.Lerp(soil, .025f, towpath), bank);
        }

        private static float DeckHeight(float x)
        {
            float t = Mathf.InverseLerp(BridgeStart, BridgeEnd, x);
            return .092f + .18f * Mathf.Sin(t*Mathf.PI);
        }

        public static float Surface(float x, float z) =>
            x >= BridgeStart && x <= BridgeEnd && Mathf.Abs(z - BridgeZ) <= 1.02f ? DeckHeight(x) : LandHeight(x,z);

        public static bool CanWalk(float x, float z)
        {
            if (Mathf.Abs(x) > 21 || Mathf.Abs(z) > 17) return false;
            if (x >= BridgeStart && x <= BridgeEnd && Mathf.Abs(z - BridgeZ) < .79f) return true;
            return Shore(x,z) > .24f;
        }

        public static void Populate(FordOrbitWorld world)
        {
            var landscape = new GameObject("Water meadow").AddComponent<FordOrbitLandscape>();
            landscape.transform.SetParent(world.Root,false);
            landscape.ink = Resources.Load<Shader>(Paint+"FordOrbitPasture");
            landscape.Ground();
            landscape.Stream();
            landscape.Bridge(world);
            landscape.Vegetation(world);
        }

        private Material Material(string label, string texture, int kind)
        {
            var material = new Material(ink) { name = label };
            if (texture != null) material.mainTexture = Resources.Load<Texture2D>(Paint+texture);
            if (kind >= 2) material.SetTexture("_BridgeShadow",Resources.Load<Texture2D>(Paint+"BridgeShadows"));
            material.SetFloat("_SurfaceKind",kind);
            generated.Add(material);
            return material;
        }

        private void Exhibit(string label, Mesh mesh, Material material)
        {
            mesh.name = label;
            generated.Add(mesh);
            var obj = new GameObject(label);
            obj.transform.SetParent(transform,false);
            obj.AddComponent<MeshFilter>().sharedMesh = mesh;
            var renderer = obj.AddComponent<MeshRenderer>();
            renderer.sharedMaterial = material;
            // Painted shadows use the actual fixed woodland and architecture footprints.
            renderer.shadowCastingMode = ShadowCastingMode.Off;
            renderer.receiveShadows = true;
        }

        private void Ground()
        {
            const int nx = 193, nz = 161;
            var vertices = new Vector3[nx*nz];
            var uv = new Vector2[vertices.Length];
            var color = new Color32[vertices.Length];
            var indices = new int[(nx-1)*(nz-1)*6];
            int t=0;
            for (int z=0; z<nz; z++)
                for (int x=0; x<nx; x++)
                {
                    int i=x+z*nx;
                    float wx=x*.5f-48, wz=z*.5f-40;
                    vertices[i]=new Vector3(wx,LandHeight(wx,wz),wz);
                    uv[i]=new Vector2((float)x/(nx-1),(float)z/(nz-1));
                    color[i]=new Color32(255,255,255,255);
                    if(x==nx-1 || z==nz-1) continue;
                    indices[t++]=i; indices[t++]=i+nx; indices[t++]=i+1;
                    indices[t++]=i+1; indices[t++]=i+nx; indices[t++]=i+nx+1;
                }
            var mesh=new Mesh { vertices=vertices,uv=uv,colors32=color,triangles=indices };
            mesh.RecalculateNormals();
            Exhibit("Worn lane, yards and pastures",mesh,Material("Painted earth","Pasture",0));
        }

        private void Stream()
        {
            const int rows=321;
            var vertices=new Vector3[rows*2];
            var indices=new int[(rows-1)*6];
            for(int i=0;i<rows;i++)
            {
                float z=i*.25f-40, middle=StreamCentre(z), radius=StreamWidth(z)+.36f;
                vertices[i*2]=new Vector3(middle-radius,WaterLevel,z);
                vertices[i*2+1]=new Vector3(middle+radius,WaterLevel,z);
                if(i==rows-1) continue;
                int k=i*6, j=i*2;
                indices[k]=j; indices[k+1]=j+2; indices[k+2]=j+1;
                indices[k+3]=j+1; indices[k+4]=j+2; indices[k+5]=j+3;
            }
            var mesh=new Mesh { vertices=vertices, triangles=indices };
            mesh.RecalculateNormals();
            Exhibit("Mill brook",mesh,Material("Shallows and moving ripple",null,2));
        }

        private void Vegetation(FordOrbitWorld world)
        {
            var art=JsonUtility.FromJson<Meadow>(Resources.Load<TextAsset>(Paint+"Meadow").text);
            var texture=Resources.Load<Texture2D>(Paint+"Woodland");
            var vertices=new List<Vector3>();
            var normals=new List<Vector3>();
            var uv=new List<Vector2>();
            var canopy=new List<Vector2>();
            var bend=new List<Vector2>();
            var colors=new List<Color32>();
            var indices=new List<int>();
            foreach (var plant in art.plants)
            {
                var type=art.types[plant.k];
                var foot=new Vector3(plant.x,LandHeight(plant.x,plant.z)+.009f,plant.z);
                float width=plant.h*type.w/type.h, sign=plant.mirror ? -1 : 1;
                float amplitude=type.name == "Boulder" ? 0 : plant.h*.020f;
                int start=vertices.Count;
                const int slices=4;
                for (int j=0;j<=slices;j++)
                {
                    float fraction=(float)j/slices;
                    for(int side=0;side<2;side++)
                    {
                        vertices.Add(foot);
                        normals.Add(Vector3.up);
                        uv.Add(new Vector2((type.u + side*type.w)/(float)texture.width,
                                           (type.v + fraction*type.h)/texture.height));
                        canopy.Add(new Vector2(sign*(side-type.root)*width,fraction*plant.h));
                        bend.Add(new Vector2(amplitude*fraction*fraction,fraction));
                        colors.Add(new Color32(255,255,255,255));
                    }
                    if(j==slices) continue;
                    int a=start+j*2;
                    indices.Add(a);indices.Add(a+2);indices.Add(a+1);
                    indices.Add(a+1);indices.Add(a+2);indices.Add(a+3);
                }
                if (plant.k < 5 && Mathf.Abs(plant.x)<21.5f && Mathf.Abs(plant.z)<17.5f)
                {
                    float trunk=Mathf.Clamp(plant.h*.095f,.22f,.43f);
                    world.PlaceSolidBox(type.name+" trunk",foot+Vector3.up*.65f,new Vector3(trunk,1.30f,trunk));
                }
            }
            var mesh=new Mesh();
            mesh.SetVertices(vertices);mesh.SetNormals(normals);mesh.SetUVs(0,uv);mesh.SetUVs(1,bend);
            mesh.SetUVs(2,canopy);mesh.SetColors(colors);mesh.SetTriangles(indices,0);
            var bounds=mesh.bounds; bounds.Expand(12);mesh.bounds=bounds;
            Exhibit("Rooted woodland and river reeds",mesh,Material("Woodland cutouts","Woodland",1));
        }

        private void Bridge(FordOrbitWorld world)
        {
            var timber=new Joinery();
            var wood=new Color32(248,239,226,255);
            var dark=new Color32(167,164,172,255);
            var iron=new Color32(112,128,148,255);
            var binding=new Color32(210,180,137,255);
            const int boards=21;
            float boardWidth=(BridgeEnd-BridgeStart)/boards;
            for (int i=0;i<boards;i++)
            {
                float x=BridgeStart+(i+.5f)*boardWidth, y=DeckHeight(x)-.053f;
                float edge=.008f*Mathf.Sin(i*13.7f);
                var paint=Color32.Lerp(new Color32(173,170,175,255),wood,.56f+.40f*Mathf.Sin(i*4.02f));
                timber.Beam(new Vector3(x,y,BridgeZ-1.02f+edge),new Vector3(x,y,BridgeZ+1.02f+edge),boardWidth-.015f,.105f,paint);
                // Recessed lap below the join. A sightline through a subpixel crack
                // should reach the next dark timber face before it reaches moving water.
                timber.Beam(new Vector3(x+boardWidth*.5f,y-.053f,BridgeZ-.99f),
                    new Vector3(x+boardWidth*.5f,y-.053f,BridgeZ+.99f),.040f,.045f,dark);
                if(i%3!=0) continue;
                foreach(float side in new[]{-1,1})
                {
                    float nail=BridgeZ+side*.65f;
                    timber.Beam(new Vector3(x-.022f,y+.054f,nail),new Vector3(x+.022f,y+.054f,nail),.036f,.015f,iron);
                }
            }
            foreach(float side in new[]{-1,1})
            {
                float z=BridgeZ+side*.925f;
                const int bays=4;
                for (int i=0;i<=bays;i++)
                {
                    float x=Mathf.Lerp(BridgeStart+.12f,BridgeEnd-.12f,(float)i/bays), y=DeckHeight(x);
                    bool sillPost = i == 0 || i == bays;
                    float cap = sillPost ? .88f : .74f;
                    timber.Beam(new Vector3(x,-.78f,z),new Vector3(x,y+cap,z),.19f,.195f,wood);
                    timber.Beam(new Vector3(x,y+cap-.09f,z),new Vector3(x,y+cap-.055f,z),.212f,.216f,dark);
                    timber.Beam(new Vector3(x,y+cap-.055f,z),new Vector3(x,y+cap+.005f,z),.218f,.222f,new Color32(236,227,216,255));
                    timber.Beam(new Vector3(x,y+.535f,z),new Vector3(x,y+.605f,z),.202f,.207f,iron);
                    if (sillPost)
                    {
                        for (int winding = 0; winding < 2; winding++)
                        {
                            float h = y + .42f + winding * .054f;
                            timber.Beam(new Vector3(x,h,z), new Vector3(x,h+.032f,z), .203f,.211f,binding);
                        }
                    }
                    if(i==bays) continue;
                    float x2=Mathf.Lerp(BridgeStart+.12f,BridgeEnd-.12f,(float)(i+1)/bays), y2=DeckHeight(x2);
                    timber.Beam(new Vector3(x,y+.59f,z),new Vector3(x2,y2+.59f,z),.127f,.142f,wood);
                    timber.Beam(new Vector3(x,y+.666f,z-side*.015f),new Vector3(x2,y2+.666f,z-side*.015f),.082f,.014f,new Color32(242,230,217,255));
                    timber.Beam(new Vector3(x,y+.25f,z),new Vector3(x2,y2+.25f,z),.075f,.091f,dark);
                    timber.Beam(new Vector3(x,y-.215f,z-side*.12f),new Vector3(x2,y2-.215f,z-side*.12f),.22f,.235f,dark);
                    timber.Beam(new Vector3(x,y-.65f,z),new Vector3(x2,y2-.21f,z),.105f,.13f,dark);
                }
                world.PlaceSolidBox("Bridge parapet",new Vector3((BridgeStart+BridgeEnd)*.5f,.41f,z),
                    new Vector3(BridgeEnd-BridgeStart-.06f,.94f,.156f));
            }
            Exhibit("Reeve's bridge",timber.Finish(),Material("Seasoned bridge oak","FootbridgeOak",3));
        }

        // The joins, sawn ends, undersides, nail heads and both faces of every rail
        // are actual surfaces. UVs follow each timber's grain through the full orbit.
        private class Joinery
        {
            private readonly List<Vector3> vertices=new(), normals=new();
            private readonly List<Vector2> uv=new();
            private readonly List<Color32> colors=new();
            private readonly List<int> indices=new();

            public void Beam(Vector3 a, Vector3 b, float width, float height, Color32 tint)
            {
                Vector3 axis=(b-a).normalized;
                Vector3 across=Vector3.Cross(axis,Mathf.Abs(axis.y)>.94f?Vector3.forward:Vector3.up).normalized*width*.5f;
                Vector3 up=Vector3.Cross(across.normalized,axis)*height*.5f;
                Vector3[] p={a-across-up,b-across-up,b+across-up,a+across-up,
                             a-across+up,b-across+up,b+across+up,a+across+up};
                Face(p[4],p[5],p[6],p[7],up,tint);
                Face(p[3],p[2],p[1],p[0],-up,tint);
                Face(p[0],p[1],p[5],p[4],-across,tint);
                Face(p[7],p[6],p[2],p[3],across,tint);
                Face(p[3],p[0],p[4],p[7],-axis,tint);
                Face(p[1],p[2],p[6],p[5],axis,tint);
            }

            private void Face(Vector3 a,Vector3 b,Vector3 c,Vector3 d,Vector3 normal,Color32 tint)
            {
                int i=vertices.Count;
                float u=(a.x+a.y)*.18f, v=(a.z+a.y)*.41f;
                float dx=Vector3.Distance(a,b)*.43f,dy=Vector3.Distance(b,c)*.86f;
                vertices.Add(a);vertices.Add(b);vertices.Add(c);vertices.Add(d);
                for(int j=0;j<4;j++) {normals.Add(normal.normalized);colors.Add(tint);}
                uv.Add(new Vector2(u,v));uv.Add(new Vector2(u+dx,v));uv.Add(new Vector2(u+dx,v+dy));uv.Add(new Vector2(u,v+dy));
                indices.Add(i);indices.Add(i+1);indices.Add(i+2);indices.Add(i);indices.Add(i+2);indices.Add(i+3);
            }

            public Mesh Finish()
            {
                var mesh=new Mesh();
                mesh.SetVertices(vertices);mesh.SetNormals(normals);mesh.SetUVs(0,uv);mesh.SetColors(colors);mesh.SetTriangles(indices,0);
                return mesh;
            }
        }

        private void OnDestroy()
        {
            foreach (var obj in generated) Destroy(obj);
        }
    }
}
