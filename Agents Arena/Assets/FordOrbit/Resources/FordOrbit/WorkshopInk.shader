Shader "Actor/FordOrbit/WorkshopInk"
{
    Properties { _MainTex ("Workshop surfaces", 2D) = "white" {} }
    SubShader
    {
        Tags { "Queue"="Geometry" "RenderType"="Opaque" }
        Pass
        {
            Cull Off ZWrite On
            CGPROGRAM
            #pragma target 3.5
            #pragma vertex Vert
            #pragma fragment Frag
            #include "UnityCG.cginc"
            #include "FordOrbitHearths.cginc"
            sampler2D _MainTex;
            struct App
            {
                float3 pos: POSITION; float3 normal: NORMAL; float2 uv: TEXCOORD0;
                float4 swatch: TEXCOORD1; half4 color: COLOR;
            };
            struct Vars
            {
                float4 pos: SV_POSITION; float2 uv: TEXCOORD0;
                nointerpolation float4 material: TEXCOORD1;
                float4 worldHeight: TEXCOORD2; nointerpolation half3 normal: TEXCOORD3;
            };
            Vars Vert(App v)
            {
                Vars o;
                o.pos=UnityObjectToClipPos(float4(v.pos,1));
                o.worldHeight=float4(mul(unity_ObjectToWorld,float4(v.pos,1)).xyz,v.pos.y);
                o.uv=v.uv;
                o.material=float4(v.swatch.xyz,v.color.r);
                o.normal=UnityObjectToWorldNormal(v.normal);
                return o;
            }
            half4 TileLevel(float2 tile, float2 uv, float level)
            {
                float width = 128 * exp2(-level);
                float2 pixel = (floor(frac(uv)*width)+.5)/width;
                return tex2Dlod(_MainTex,float4((tile+pixel)/float2(8,4),0,level));
            }
            half4 Frag(Vars i): SV_Target
            {
                float cell=i.material.x;
                float2 tile=float2(fmod(cell,8),3-floor(cell/8));
                // When a surface tips away during an orbit, its tiny painted marks share a
                // screen cell. Use the unwrapped coordinates for derivatives and keep reads
                // at texel centres inside this material even at the edge of an atlas tile.
                float2 dx=ddx(i.uv*128), dy=ddy(i.uv*128);
                float level=clamp(.5*log2(max(1.,max(dot(dx,dx),dot(dy,dy))))-.40,0.,4.);
                // Preserve the thin, alpha-cut stems in the sill boxes.
                if (cell==20) level=0.;
                float base=floor(level);
                half4 pigment=lerp(TileLevel(tile,i.uv,base),TileLevel(tile,i.uv,base+1),frac(level));
                clip(pigment.a-.5);
                if (i.material.y>.5) return half4(pigment.rgb,1);

                // The original cel already contains the slate laps, grain and edge light.
                // Three broad planes of colour keep it legible at the scale of the villager.
                float3 normal=normalize(i.normal);
                float sun=dot(normal,normalize(float3(-.48,.85,-.51)));
                half3 plane=lerp(half3(.73,.75,.84),half3(.92,.91,.95),step(-.18,sun));
                plane=lerp(plane,half3(1.05,1.01,.99),step(.50,sun));
                float eave=i.material.z;
                if (eave>0)
                {
                    // Timber cornices leave a broken ink shadow on the plaster and logs.
                    float3 p=floor(i.worldHeight.xyz*24);
                    float edge=FordInkGrain(floor(p/float3(3,5,3)))*.075;
                    float depth=eave-i.worldHeight.w;
                    float shade=step(0,depth)*step(depth,.21+edge);
                    plane*=lerp(half3(1,1,1),half3(.67,.67,.74),shade);
                }
                half3 dye=plane*i.material.w;
                #if !defined(UNITY_COLORSPACE_GAMMA)
                    dye*=dye;
                #endif
                return half4(FordOrbitLitInk(pigment.rgb*dye,i.worldHeight.xyz,normal),1);
            }
            ENDCG
        }
    }
}
