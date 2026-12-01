using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        public TextAsset villageGeometry;
        public Texture2D joinery;
        private readonly Dictionary<string, Mesh> solids = new();
        private sealed class SolidInk
        {
            public MeshRenderer surface;
            public readonly MaterialPropertyBlock properties = new();
        }
        private readonly Dictionary<SpriteRenderer,SolidInk> reliefDrawings = new();
        private static readonly int SourceFrameId = Shader.PropertyToID("_FordSourceFrame");
        private static readonly int SolidViewId = Shader.PropertyToID("_FordRelief");
        private static readonly int FlipSolidId = Shader.PropertyToID("_FordMirror");

        private void PrepareGeometry()
        {
            using var reader = new BinaryReader(new MemoryStream(villageGeometry.bytes));
            if (Encoding.ASCII.GetString(reader.ReadBytes(4)) != "FRD1") throw new InvalidDataException("Ford geometry format");
            int total = reader.ReadInt32();
            for (int s = 0; s < total; s++)
            {
                string name = Encoding.UTF8.GetString(reader.ReadBytes(reader.ReadByte()));
                int width = reader.ReadUInt16(), height = reader.ReadUInt16(), count = reader.ReadInt32();
                var position = new Vector3[count];
                var texture = new Vector2[count];
                var colours = new Color[count];
                var triangles = new int[count];
                for (int i=0; i<count; i++)
                {
                    float x=reader.ReadSingle(), y=reader.ReadSingle(), elevation=reader.ReadSingle();
                    position[i]=new Vector3(x,-y,elevation)/map.pixelsPerUnit;
                    float u=reader.ReadSingle(), v=reader.ReadSingle();
                    // The joinery sheet has its own UV space. Primary UVs use native
                    // pixels relative to the sprite pivot, independent of atlas packing.
                    texture[i] = u<0 ? new Vector2(-1024+u/96,1-v/96) : new Vector2(u-width*.5f,height-v);
                    float dye=reader.ReadSingle(); colours[i]=new Color(dye,dye,dye,1); triangles[i]=i;
                }
                var mesh=new Mesh {name=name+" relief", hideFlags=HideFlags.DontSave, vertices=position,uv=texture,colors=colours,triangles=triangles};
                // The vertex shader projects upright height towards the screen's top at any bearing.
                float extent=(width+height)*2f/map.pixelsPerUnit;
                mesh.bounds=new Bounds(Vector3.zero,Vector3.one*extent);
                mesh.UploadMeshData(true);
                solids.Add(name,mesh);
            }
        }

        private void AttachGeometry(SpriteRenderer drawing,Mesh mesh,bool mirror)
        {
            drawing.enabled=false;
            var body = new GameObject("World geometry");
            body.transform.SetParent(drawing.transform,false);
            body.AddComponent<MeshFilter>().sharedMesh=mesh;
            var ink=new SolidInk {surface=body.AddComponent<MeshRenderer>()};
            ink.surface.sortingOrder=drawing.sortingOrder;
            ink.properties.SetFloat(SolidViewId,1);
            ink.properties.SetFloat(FlipSolidId,mirror?-1:1);
            reliefDrawings.Add(drawing,ink);
            SyncGeometry(drawing,ink);
        }

        private static void SyncGeometry(SpriteRenderer drawing,SolidInk ink)
        {
            var sprite=drawing.sprite;
            var rect=sprite.rect;
            var sheet=sprite.texture;
            ink.properties.SetVector(SourceFrameId,new Vector4(rect.x+sprite.pivot.x,rect.y+sprite.pivot.y,1f/sheet.width,1f/sheet.height));
            ink.properties.SetVector("_FordTrim",new Vector4(-sprite.pivot.x,-sprite.pivot.y,rect.width-sprite.pivot.x,rect.height-sprite.pivot.y));
            ink.surface.sharedMaterial=drawing.sharedMaterial;
            ink.surface.SetPropertyBlock(ink.properties);
        }
    }
}
