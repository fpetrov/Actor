Shader "Actor/FordOrbit/Brazier Ink"
{
    Properties
    {
        [PerRendererData] _MainTex ("Wick cel", 2D) = "white" {}
        _IsFlame ("Use wick cel", Float) = 0
        _Kindle ("Live coals", Float) = 0
    }
    SubShader
    {
        Tags { "Queue"="AlphaTest+10" "RenderType"="TransparentCutout" "DisableBatching"="True" "CanUseSpriteAtlas"="True" }
        Cull Off ZWrite On
        Pass
        {
            CGPROGRAM
            #pragma target 3.0
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            #include "FordOrbitHearths.cginc"
            sampler2D _MainTex;
            float _IsFlame, _Kindle;
            struct Vertex { float4 position : POSITION; float3 normal : NORMAL; float2 uv : TEXCOORD0; fixed4 color : COLOR; };
            struct Fragment
            {
                float4 position : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 world : TEXCOORD1;
                float3 normal : TEXCOORD2;
                fixed4 color : COLOR;
            };
            Fragment vert(Vertex v)
            {
                Fragment o;
                o.position = UnityObjectToClipPos(v.position);
                o.world = mul(unity_ObjectToWorld,v.position).xyz;
                o.normal = UnityObjectToWorldNormal(v.normal);
                o.uv = v.uv;
                o.color = v.color;
                return o;
            }
            fixed4 frag(Fragment i) : SV_Target
            {
                if (_IsFlame > .5)
                {
                    fixed4 cel = tex2D(_MainTex,i.uv);
                    clip(cel.a-.40);
                    return fixed4(cel.rgb,1);
                }
                float grain = FordInkGrain(floor(i.world*26.));
                float facet = dot(i.normal,normalize(float3(-.48,.88,-.32)));
                half3 pigment = i.color.rgb * (.91 + .13*facet + .046*(step(.76,grain)-.3));
                half3 coals = lerp(half3(.43,.16,.13),half3(.80,.37,.16),step(.64,grain));
                #ifndef UNITY_COLORSPACE_GAMMA
                    pigment = GammaToLinearSpace(pigment);
                    coals = GammaToLinearSpace(coals);
                #endif
                half3 ink = FordOrbitLitInk(pigment,i.world,i.normal);
                return fixed4(lerp(ink,coals,i.color.a*_Kindle),1);
            }
            ENDCG
        }
    }
}
