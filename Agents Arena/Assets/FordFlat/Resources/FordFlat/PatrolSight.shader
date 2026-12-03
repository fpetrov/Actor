Shader "Ford/PatrolSight"
{
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "IgnoreProjector"="True" }
        Cull Off ZWrite Off
        Blend SrcAlpha OneMinusSrcAlpha

        Pass
        {
            CGPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #include "UnityCG.cginc"

            struct Vertex { float4 position : POSITION; fixed4 pigment : COLOR; };
            struct Sample { float4 position : SV_POSITION; fixed4 pigment : COLOR; };

            Sample Vert(Vertex input)
            {
                Sample output;
                output.position = UnityObjectToClipPos(input.position);
                output.pigment = input.pigment;
                return output;
            }

            fixed4 Frag(Sample input) : SV_Target
            {
                fixed3 ink = input.pigment.rgb;
                #ifndef UNITY_COLORSPACE_GAMMA
                ink = GammaToLinearSpace(ink);
                #endif
                return fixed4(ink, input.pigment.a);
            }
            ENDCG
        }
    }
}
