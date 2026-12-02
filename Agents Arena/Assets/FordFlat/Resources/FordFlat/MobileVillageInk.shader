Shader "Actor/Ford/Mobile Village Ink"
{
    Properties
    {
        [PerRendererData] _MainTex ("Drawing", 2D) = "white" {}
        _FordLight ("Village light", 2D) = "black" {}
        [NoScaleOffset] _FordOwners ("Light sources", 2D) = "black" {}
        [NoScaleOffset] _FordCelGlass ("Painted windows", 2D) = "black" {}
        _WorldToLight ("World to light UV", Vector) = (1,1,0,1)
        _LightResponse ("Reflected light", Float) = 1
        _FordInkPass ("Coverage pass", Float) = 0
        _FordSurface ("Receiving surface", Float) = 0
        _FordUseCelGlass ("Use drawn window mask", Float) = 0
        _FordBend ("Rooted leaf bend", Vector) = (0,0,0,0.03125)
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "RenderPipeline"="UniversalPipeline" "CanUseSpriteAtlas"="True" "DisableBatching"="True" }
        Cull Off ZTest Always ZWrite Off
        Blend SrcAlpha OneMinusSrcAlpha, One OneMinusSrcAlpha
        Pass
        {
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma target 3.0
            #include "Packages/com.unity.render-pipelines.universal/Shaders/2D/Include/Core2D.hlsl"
            TEXTURE2D(_MainTex); SAMPLER(sampler_MainTex);
            TEXTURE2D(_FordLight); SAMPLER(sampler_FordLight);
            TEXTURE2D(_FordOwners); SAMPLER(sampler_FordOwners);
            TEXTURE2D(_FordCelGlass); SAMPLER(sampler_FordCelGlass);
            CBUFFER_START(UnityPerMaterial)
                float4 _WorldToLight, _FordBend;
                float _LightResponse, _FordInkPass, _FordSurface, _FordUseCelGlass;
            CBUFFER_END
            float4 _FordSky, _FordMapSize, _FordViewAxes, _FordStrike;
            float4 _FordTorches[16], _FordEmitters[64];
            int _FordTorchCount;
            struct Input { float3 pos:POSITION; float2 uv:TEXCOORD0; half4 color:COLOR; };
            struct Output { float4 pos:SV_POSITION; float2 uv:TEXCOORD0; float2 ground:TEXCOORD1; half4 color:COLOR; };
            Output Vert(Input v)
            {
                Output o;
                float2 flip = unity_SpriteProps.xy;
                bool hasSpriteData = all(abs(flip) > .5);
                float3 local = UnityFlipSprite(v.pos, hasSpriteData ? flip : float2(1,1));
                float3 world = TransformObjectToWorld(local);
                if (_FordBend.x != 0)
                    world.xy += _FordViewAxes.xy * _FordBend.x * _FordBend.w *
                        saturate((local.y / _FordBend.w + _FordBend.y) * _FordBend.z);
                o.pos = TransformWorldToHClip(world);
                o.uv = v.uv;
                o.ground = world.xy * _WorldToLight.xy + _WorldToLight.zw;
                o.color = v.color * (hasSpriteData ? unity_SpriteColor : half4(1,1,1,1));
                return o;
            }
            half4 Frag(Output i):SV_Target
            {
                // A single sorted sprite now draws its full coverage, including its edges.
                if (_FordInkPass == 2) discard;
                half4 ink = SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, i.uv) * i.color;
                clip(ink.a - .008);
                float2 pixel = floor(float2(i.ground.x,1-i.ground.y) * _FordMapSize.xy) + .5;
                half4 pool = SAMPLE_TEXTURE2D(_FordLight,sampler_FordLight,i.ground);
                float3 owners = SAMPLE_TEXTURE2D(_FordOwners,sampler_FordOwners,i.ground).rgb;
                int a = clamp((int)round(owners.r*255),0,63), b = clamp((int)round(owners.g*255),0,63);
                float2 thresholds = float2(_FordEmitters[a].z,_FordEmitters[b].z);
                float2 lit = smoothstep(thresholds-.14, thresholds+.14, _FordSky.w);
                half3 light = pool.rgb * pool.a * lerp(lit.x,lit.y,owners.b);
                for (int t=0; t<_FordTorchCount; t++)
                {
                    float4 torch = _FordTorches[t];
                    float band = floor(saturate(1-length((pixel-torch.xy)*float2(1,1.36))/max(.001,torch.z))*30+.5)/30;
                    light += half3(1,.45,.092) * band * band * lerp(.32,1.18,_FordSky.w);
                }
                float warm = smoothstep(.035,.23,ink.r-ink.b) * smoothstep(.12,.45,ink.r);
                float glow = _FordSurface == 3 ? warm : 0;
                if (_FordUseCelGlass > .5)
                    glow = warm * SAMPLE_TEXTURE2D(_FordCelGlass,sampler_FordCelGlass,i.uv).a * _FordSky.w;
                if (_FordSurface == 4) glow = smoothstep(.04,.14,ink.g-ink.r);
                if (_FordSurface == 5) glow = smoothstep(.14,.38,ink.g-ink.b);
                half3 color = lerp(ink.rgb * _FordSky.rgb, ink.rgb, saturate(glow));
                light += half3(.49,.63,.91)*_FordStrike.z*.3;
                color += light * _LightResponse * (.53 + 2.15*dot(ink.rgb,half3(.24,.64,.12))) * (1-saturate(color));
                return half4(color,ink.a);
            }
            ENDHLSL
        }
    }
}
