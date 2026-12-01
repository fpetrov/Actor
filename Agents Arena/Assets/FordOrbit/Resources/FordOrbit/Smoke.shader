Shader "Actor/FordOrbit/Chimney smoke"
{
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "DisableBatching"="True" }
        Cull Off ZWrite Off Blend SrcAlpha OneMinusSrcAlpha
        Pass
        {
            CGPROGRAM
            #include "UnityCG.cginc"
            #pragma vertex Vert
            #pragma fragment Frag
            struct Input { float4 vertex:POSITION; float2 uv:TEXCOORD0; float2 clock:TEXCOORD1; };
            struct Varyings { float4 pos:SV_POSITION; float2 uv:TEXCOORD0; float2 life:TEXCOORD1; };
            Varyings Vert(Input v)
            {
                Varyings o;
                float t=frac(_Time.y*.20 + v.clock.x);
                float size=lerp(.13,.66,t);
                float3 pos=mul(unity_ObjectToWorld,v.vertex).xyz;
                float curl=sin(t*8 + v.clock.y)*t*.105;
                pos += float3(.88*t*t+curl, 1.5*t, .34*t*t);
                pos += (UNITY_MATRIX_I_V._m00_m10_m20*(v.uv.x-.5) +
                        UNITY_MATRIX_I_V._m01_m11_m21*(v.uv.y-.5)) * size;
                o.pos=UnityWorldToClipPos(pos);o.uv=v.uv; o.life=float2(t,v.clock.y);
                return o;
            }
            fixed4 Frag(Varyings i):SV_Target
            {
                float2 p=(floor(i.uv*16)+.5)/16-.5;
                p.x += .13*sin(p.y*9+i.life.y);
                float shape = 1-smoothstep(.11,.47,length(p*float2(1.13,.95)));
                float ink = floor(shape*5)/5;
                clip(ink-.01);
                float age=i.life.x;
                float opacity=ink*(1-age)*smoothstep(0,.065,age)*.48;
                return fixed4(lerp(half3(.46,.405,.425),half3(.70,.635,.60),saturate(.42+p.y+age*.4)),opacity);
            }
            ENDCG
        }
    }
}
