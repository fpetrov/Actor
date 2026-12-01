Shader "Actor/Instrument Glass"
{
    Properties { [PerRendererData] _MainTex("Sprite",2D)="white" {} }
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "IgnoreProjector"="True" "CanUseSpriteAtlas"="True" "RenderPipeline"="UniversalPipeline" }
        Cull Off ZWrite Off Blend SrcAlpha OneMinusSrcAlpha
        Pass
        {
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #include "Packages/com.unity.render-pipelines.universal/Shaders/2D/Include/Core2D.hlsl"
            #include "StationLighting.hlsl"
            #pragma multi_compile_instancing
            struct Attributes { float3 positionOS:POSITION; float2 uv:TEXCOORD0; half4 color:COLOR; UNITY_VERTEX_INPUT_INSTANCE_ID };
            struct Varyings { float4 positionCS:SV_POSITION; float2 uv:TEXCOORD0; half4 color:COLOR; };
            TEXTURE2D(_MainTex); SAMPLER(sampler_MainTex);
            Varyings Vert(Attributes i) { UNITY_SETUP_INSTANCE_ID(i); SetUpSpriteInstanceProperties(); Varyings o; o.positionCS=TransformObjectToHClip(UnityFlipSprite(i.positionOS,unity_SpriteProps.xy)); o.uv=i.uv; o.color=i.color*unity_SpriteColor; return o; }
            half4 Frag(Varyings i):SV_Target
            {
                half4 c=SAMPLE_TEXTURE2D(_MainTex,sampler_MainTex,i.uv);
                half glass = saturate((min(c.g,c.b)-c.r-.20h)*2.5h);
                float sweep = frac(i.uv.x - _ActorStationTime * .20);
                half signal = exp2(-8 * sweep);
                half trace = .75h + .25h * sin(i.uv.y * 105);
                half3 phosphor = lerp(half3(.13,.45,.33), half3(.58,.94,.67), signal) * trace;
                phosphor = lerp(phosphor, half3(.94,.36,.11), saturate(_ActorStationEmergency));
                c.rgb = ActorStationLighting(lerp(c.rgb,phosphor,glass));
                return c*i.color;
            }
            ENDHLSL
        }
    }
}
