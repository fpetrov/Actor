Shader "Actor/FordOrbit/Painted Cels"
{
    Properties
    {
        _MainTex ("Eight painted cels", 2D) = "black" {}
        _ViewDepth ("Registered depth and surface IDs", 2D) = "black" {}
        _Cutouts ("Source cutout masks", 2D) = "white" {}
        [HideInInspector] _Foot ("World origin of the drawings", Vector) = (0,0,0,0)
        [HideInInspector] _Frame ("Cel width, height and bottom-left pivot", Vector) = (1,1,0,0)
        [HideInInspector] _PixelsPerUnit ("Drawing scale", Float) = 26
        [HideInInspector] _IsBridge ("Bridge support", Float) = 0
        [HideInInspector] _LocalStand ("Painting registered to tripod axes", Float) = 0
        [HideInInspector] _Kindle ("Glowing oil and coals", Float) = 0
        [HideInInspector] _CoverageProof ("Paint source diagnostic", Float) = 0
    }
    SubShader
    {
        Tags { "Queue"="AlphaTest" "RenderType"="TransparentCutout" "DisableBatching"="True" }
        Pass
        {
            Cull Off ZWrite On
            CGPROGRAM
            #pragma target 3.5
            #pragma vertex Vert
            #pragma fragment Frag
            #include "UnityCG.cginc"
            #include "FordOrbitHearths.cginc"

            sampler2D _MainTex, _ViewDepth, _Cutouts;
            float4 _Foot, _Frame;
            float _PixelsPerUnit, _IsBridge, _CoverageProof, _LocalStand, _Kindle;

            struct Input
            {
                float4 position : POSITION;
                float3 normal : NORMAL;
                float2 uv : TEXCOORD0;
                float4 swatch : TEXCOORD1;
            };
            struct Varying
            {
                float4 position : SV_POSITION;
                float3 world : TEXCOORD0;
                nointerpolation float3 normal : TEXCOORD1;
                float2 uv : TEXCOORD2;
                nointerpolation float material : TEXCOORD3;
                nointerpolation float bearing : TEXCOORD4;
                nointerpolation float trim : TEXCOORD5;
            };

            Varying Vert(Input v)
            {
                Varying o;
                o.position = UnityObjectToClipPos(v.position);
                o.world = mul(unity_ObjectToWorld,v.position).xyz;
                o.normal = UnityObjectToWorldNormal(v.normal);
                o.uv = v.uv;
                o.trim = v.swatch.w;
                o.material = _IsBridge > .5 ? 25. : v.swatch.x;
                float3 cameraRight = UNITY_MATRIX_V[0].xyz;
                if (_LocalStand>.5) cameraRight = mul((float3x3)unity_WorldToObject,cameraRight);
                o.bearing = frac(atan2(-cameraRight.z,cameraRight.x) * .1591549431 + 1.) * 8.;
                return o;
            }

            static const float2 Bearings[8] = {
                float2(0,1), float2(.70710678,.70710678), float2(1,0), float2(.70710678,-.70710678),
                float2(0,-1), float2(-.70710678,-.70710678), float2(-1,0), float2(-.70710678,.70710678)
            };

            struct Impression
            {
                half4 color;
                float trust;
            };

            // Query one orthographic photograph at the current physical surface. The colour
            // and depth are picked from precisely the same pixel, including the atlas border.
            Impression ReadDrawing(int index, float3 relative, float3 normal, float material)
            {
                float2 heading = Bearings[index];
                float3 across = float3(heading.y,0,-heading.x);
                float3 up = float3(.68199836*heading.x,.73135370,.68199836*heading.y);
                float3 inward = float3(.73135370*heading.x,-.68199836,.73135370*heading.y);
                float2 projected = _Frame.zw + _PixelsPerUnit * float2(dot(relative,across),dot(relative,up));
                float2 pixel = floor(projected) + .5;
                float2 tile = float2(index & 3, 1-(index >> 2));
                float2 uv = (tile + clamp(pixel,.5,_Frame.xy-.5)/_Frame.xy) / float2(4,2);
                float4 record = tex2Dlod(_ViewDepth,float4(uv,0,0));
                half4 paint = tex2Dlod(_MainTex,float4(uv,0,0));

                float depth = dot(floor(record.rg*255.+.5),float2(256.,1.))*(24./65535.)-12.;
                float incidence = dot(normal,inward);
                // The visible surface at the centre of a cel pixel can lie slightly
                // nearer or farther, especially when a roof is seen edge-on.
                float2 offset = (pixel-projected)/_PixelsPerUnit;
                float expected = dot(relative,inward);
                if (abs(incidence)>.12)
                    expected -= dot(normal,across*offset.x+up*offset.y)/incidence;
                float gap = abs(depth-expected);
                float tolerance = .018 + .80/(_PixelsPerUnit*max(.21,abs(incidence)));
                float fit = 1.-smoothstep(.42*tolerance,tolerance,gap);
                float same = 1.-step(.5,abs(floor(record.b*255.+.5)-material));
                float onsheet = all(pixel > 0.) && all(pixel < _Frame.xy) ? 1. : 0.;
                Impression result;
                result.color = paint;
                result.trust = fit * same * onsheet * step(.5,record.a);
                return result;
            }

            // A closed underside or a narrow join can be invisible from every capture.
            // Its ink is the local material's shadow pigment rather than a projection
            // through the door, wheel or chimney in front of it.
            half3 JoinInk(float material)
            {
                half3 rgb = half3(.28,.205,.195);
                if (material==1) rgb=half3(.43,.36,.32);
                else if (material==2 || material==3 || material==24) rgb=half3(.30,.275,.33);
                else if (material==5) rgb=half3(.39,.26,.23);
                else if (material==7 || material==15) rgb=half3(.22,.21,.24);
                else if (material==8 || material==23) rgb=half3(.48,.39,.29);
                else if (material==11) rgb=half3(.88,.63,.30);
                else if (material==13 || material==17 || material==20) rgb=half3(.26,.30,.28);
                else if (material==26 || material==31) rgb=half3(.18,.14,.18);
                else if (material==27) rgb=half3(.28,.24,.28);
                else if (material==28 || material==30) rgb=half3(.45,.35,.29);
                #ifndef UNITY_COLORSPACE_GAMMA
                    rgb = GammaToLinearSpace(rgb);
                #endif
                return rgb;
            }

            half4 PrintColor(half4 paint, float trust, Varying i, float3 n)
            {
                half3 ink = paint.rgb;
                if (_CoverageProof>.5)
                    return trust>.025 ? half4(0,1,0,1) : half4(1,0,0,1);
                if (i.material!=11)
                {
                    // A cel already contains its neutral dusk shade. Remove only the
                    // common ambient tint before applying live window and torch light.
                    #ifdef UNITY_COLORSPACE_GAMMA
                        ink /= half3(.94,.95,1.);
                    #else
                        ink /= half3(.87,.90,1.);
                    #endif
                    ink = FordOrbitLitInk(ink,i.world,n);
                }
                if (i.material==31 && _Kindle>.5)
                {
                    // Each ash-white notch painted into the cold bed becomes a live ember.
                    half3 cold = paint.rgb;
                    #ifndef UNITY_COLORSPACE_GAMMA
                        cold = LinearToGammaSpace(cold);
                    #endif
                    half hot = smoothstep(.14,.39,dot(cold,half3(.25,.6,.15)));
                    half3 coal = lerp(half3(.42,.14,.12),half3(1.,.68,.29),hot);
                    #ifndef UNITY_COLORSPACE_GAMMA
                        coal = GammaToLinearSpace(coal);
                    #endif
                    ink=lerp(ink,coal,.84);
                }
                return half4(ink,1);
            }
            half4 Frag(Varying i) : SV_Target
            {
                if (i.trim >= 100.)
                {
                    int visible = (int)floor(i.bearing+.5) & 7;
                    clip(.1-abs(i.trim-100.-visible));
                    half4 stroke=tex2Dlod(_MainTex,float4(i.uv,0,0));
                    clip(stroke.a-.5);
                    return PrintColor(stroke,1.,i,normalize(i.normal));
                }
                // Preserve the punched holes in the little flower-box cards. Their brick
                // backdrop is another surface with its own painting and depth.
                if (i.material==20)
                {
                    float2 texel = floor(frac(i.uv)*128.)+.5;
                    clip(tex2Dlod(_Cutouts,float4((float2(4,1)+texel/128.)/float2(8,4),0,0)).a-.5);
                }
                float3 n = normalize(i.normal);
                // The three copies of the same drawn tripod stand at different world yaws.
                float3 plateNormal = n;
                float3 rel = i.world-_Foot.xyz;
                if (_LocalStand>.5)
                {
                    plateNormal = mul((float3x3)unity_WorldToObject,n);
                    rel = mul(unity_WorldToObject,float4(i.world,1)).xyz;
                }
                int left = (int)floor(i.bearing) & 7;
                int right = (left+1) & 7;
                Impression a = ReadDrawing(left,rel,plateNormal,i.material);
                Impression b = ReadDrawing(right,rel,plateNormal,i.material);
                float blend = smoothstep(.12,.88,frac(i.bearing));
                float wa = a.trust*(1.-blend);
                float wb = b.trust*blend;
                half4 paint;
                float trust = wa+wb;
                if (trust>.045)
                {
                    paint = (a.color*wa+b.color*wb)/trust;
                }
                else
                {
                    // At a stop the perspective camera can see just behind a beam that
                    // the matching orthographic view hid. Search neighbouring drawings
                    // for this same depth/material, walking out from the requested yaw.
                    Impression best = a;
                    if (b.trust>best.trust) best=b;
                    [loop] for (int stepIndex=1;stepIndex<=3 && best.trust<.70;stepIndex++)
                    {
                        Impression lower = ReadDrawing((left-stepIndex+8)&7,rel,plateNormal,i.material);
                        Impression upper = ReadDrawing((right+stepIndex)&7,rel,plateNormal,i.material);
                        if (lower.trust>best.trust) best=lower;
                        if (upper.trust>best.trust) best=upper;
                    }
                    trust = best.trust;
                    paint = trust>.025 ? best.color : half4(JoinInk(i.material),1);
                }
                // Alpha comes from the final Aseprite composite, including its erasures.
                clip(paint.a-.5);
                return PrintColor(paint,trust,i,n);
            }
            ENDCG
        }
    }
}
