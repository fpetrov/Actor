Shader "Actor/Station Fog"
{
    Properties
    {
        _Backdrop("Public Space Backdrop", 2D) = "black" {}
        _DeckPlan("Immutable Authored Floor Only", 2D) = "black" {}
        _DeckPlanStrength("Public Floor Silhouette", Range(0,1)) = .65
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "IgnoreProjector"="True" "RenderPipeline"="UniversalPipeline" }
        Cull Off ZWrite Off Blend SrcAlpha OneMinusSrcAlpha
        Pass
        {
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "StationBackdrop.hlsl"
            TEXTURE2D(_DeckPlan); SAMPLER(sampler_DeckPlan);
            CBUFFER_START(UnityPerMaterial)
                half _DeckPlanStrength;
            CBUFFER_END
            struct Attributes { float3 positionOS:POSITION; half4 color:COLOR; };
            struct Varyings { float4 positionCS:SV_POSITION; float2 world:TEXCOORD0; half alpha:TEXCOORD1; };
            Varyings Vert(Attributes i)
            {
                Varyings o; o.positionCS=TransformObjectToHClip(i.positionOS);
                o.world=TransformObjectToWorld(i.positionOS).xy; o.alpha=i.color.a; return o;
            }
            half4 Frag(Varyings i):SV_Target
            {
                float edge = saturate(i.alpha);
                float2 world = i.world;
                float2 tide = float2(.026, -.016) * _ActorStationTime;
                float2 flow = world * .66 + tide;
                float broad = ActorMistNoise(flow);
                float warp = ActorMistNoise(float2(-flow.y,flow.x) + 4.7);
                float2 filament = float2(world.x + .72 * world.y, world.y - .42 * world.x);
                float eddy = ActorMistNoise(filament * float2(1.55,2.4) + float2(2.1*warp,-2.5*broad) - tide*.55);
                float density = saturate(broad * .48 + eddy * .52);
                // A veil of variable thickness rolls inward from the permitted boundary.
                float reach = lerp(.63, 1.0, smoothstep(.25,.78,eddy));
                float distorted = saturate(edge / reach);
                half alpha = edge >= 1 ? 1 : smoothstep(0, 1, distorted);
                float2 uv = (world - float2(2.55,-2.925)) / float2(14.1,18.65) + .5;
                half4 chart = SAMPLE_TEXTURE2D(_DeckPlan,sampler_DeckPlan,saturate(uv));
                float inChart = all(uv >= 0) && all(uv <= 1) ? chart.a : 0;
                half3 ink = lerp(half3(.004,.010,.020),half3(.027,.061,.059),density);
                half3 space = ActorStationBackdrop(world);
                half3 color = lerp(space * .78h, ink, .65h);
                // Limit engraving strokes to a subpixel width even where the field flattens.
                float band = (eddy + broad * .48) * 5.5;
                float distanceToLine = abs(frac(band + .5) - .5);
                float aa = max(.0001, fwidth(band));
                half contour = 1 - smoothstep(0, 1.15 * aa, distanceToLine);
                color += half3(.008,.016,.014) * contour * smoothstep(.30,.70,warp);
                half paper = dot(chart.rgb, half3(.21,.72,.07));
                color += half3(.007,.012,.009) * inChart * _DeckPlanStrength * paper;
                half fringe = 4 * distorted * (1 - distorted);
                float vapor = smoothstep(.30,.82,eddy);
                color += lerp(half3(.018,.042,.051),half3(.075,.12,.099),vapor) * fringe;
                return half4(color, alpha);
            }
            ENDHLSL
        }
    }
}
