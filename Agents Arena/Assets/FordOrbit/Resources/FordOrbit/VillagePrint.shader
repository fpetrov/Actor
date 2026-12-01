Shader "Actor/FordOrbit/Village Print"
{
    Properties
    {
        _MainTex ("Village", 2D) = "black" {}
        _Pigments ("Dusk pigments", 2D) = "grey" {}
    }
    SubShader
    {
        Tags { "Queue"="Geometry" "RenderType"="Opaque" }
        Pass
        {
            Cull Off ZWrite Off ZTest Always
            CGPROGRAM
            #include "UnityCG.cginc"
            #pragma vertex vert_img
            #pragma fragment Print
            sampler2D _MainTex, _Pigments;
            float4 _MainTex_TexelSize;
            half Luma(half3 c) { return dot(c,half3(.24,.61,.15)); }
            half4 Print(v2f_img i) : SV_Target
            {
                float2 cell = abs(_MainTex_TexelSize.xy);
                float2 uv = (floor(i.uv / cell) + .5) * cell;
                half3 color = tex2D(_MainTex,uv).rgb;
                // Pick out the shaded side of a broad change in value, leaving texture inside
                // a plane alone. The result is a one-cell broken ink line at colour boundaries.
                half light = max(Luma(tex2D(_MainTex,uv+float2(cell.x,0)).rgb),
                                 Luma(tex2D(_MainTex,uv+float2(0,cell.y)).rgb));
                #ifdef UNITY_COLORSPACE_GAMMA
                    half edge = smoothstep(.12,.31, light-Luma(color));
                    half3 paint = color;
                #else
                    half edge = smoothstep(.055,.18, light-Luma(color));
                    half3 paint = LinearToGammaSpace(color);
                #endif
                paint *= 1-.115*edge;
                float3 index = floor(saturate(paint)*31 + .5);
                float2 swatch = (float2(index.r + 32*index.b, index.g) + .5)/float2(1024,32);
                half3 pigment = tex2D(_Pigments,swatch).rgb;
                #ifndef UNITY_COLORSPACE_GAMMA
                    paint = GammaToLinearSpace(paint);
                #endif
                return half4(lerp(paint, pigment, .52),1);
            }
            ENDCG
        }
    }
}
