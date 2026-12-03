Shader "Hidden/Actor/Ford Mobile Village Display"
{
    Properties
    {
        _MainTex ("Village frame", 2D) = "black" {}
        [HideInInspector] _FordEncodeSRGB ("Encode for a linear backbuffer", Float) = 0
    }
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" }
        Cull Off ZWrite Off ZTest Always
        Pass
        {
            HLSLPROGRAM
            #pragma target 3.0
            #pragma vertex Vert
            #pragma fragment Frag

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.core/ShaderLibrary/Color.hlsl"

            TEXTURE2D(_MainTex);
            float _FordEncodeSRGB;

            struct Input { float3 position : POSITION; float2 uv : TEXCOORD0; };
            struct Varyings { float4 position : SV_POSITION; float2 uv : TEXCOORD0; };

            Varyings Vert(Input v)
            {
                Varyings o;
                o.position = TransformObjectToHClip(v.position);
                o.uv = v.uv;
                return o;
            }

            half4 Frag(Varyings v) : SV_Target
            {
                half3 color = SAMPLE_TEXTURE2D(_MainTex, sampler_PointClamp, v.uv).rgb;
                if (_FordEncodeSRGB > .5) color = LinearToSRGB(color);
                return half4(color, 1);
            }
            ENDHLSL
        }
    }
}
