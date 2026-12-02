Shader "Actor/Ford/Window Light"
{
    Properties
    {
        [HideInInspector] _FordInkPass ("All, solid or partial coverage", Float) = 0
        [HideInInspector] _FordDepthWrite ("Write opaque coverage", Float) = 1
        [PerRendererData] _MainTex ("Drawing", 2D) = "white" {}
        [NoScaleOffset] _FordTurnInk ("Turn paint tiles", 2D) = "black" {}
        [NoScaleOffset] _FordTurnSite ("Turn light registrations", 2D) = "black" {}
        [NoScaleOffset] _FordTurnIndex ("Turn tile indices", 2D) = "black" {}
        [HideInInspector] _FordTurnSize ("Native size, padding and rail", Vector) = (0,0,0,0)
        [HideInInspector] _FordTurnLayout ("Frame centre and tile count", Vector) = (0,0,0,0)
        [HideInInspector] _FordAtlasPhases ("Inverse rows per phase and phase count", Vector) = (.5,1,0,0)
        _FordLight ("Village light", 2D) = "black" {}
        [NoScaleOffset] _FordOwners ("Source indices", 2D) = "black" {}
        [NoScaleOffset] _FordLightFoot ("Map location under painted texel", 2D) = "black" {}
        [HideInInspector] _FordUseLightFoot ("Use painted light registration", Float) = 0
        [HideInInspector] _FordFootBounds ("Ground footprint", Vector) = (0,0,0,0)
        [HideInInspector] _FordFootSign ("Map X direction", Float) = 1
        [HideInInspector] _FordCelSources ("Facade windows", Vector) = (0,0,0,0)
        [NoScaleOffset] _FordNorthRail ("North rail ink", 2D) = "black" {}
        [NoScaleOffset] _FordSouthRail ("South rail ink", 2D) = "black" {}
        [NoScaleOffset] _FordCelGlass ("Directional window paint", 2D) = "black" {}
        [HideInInspector] _FordUseCelGlass ("Use drawn window mask", Float) = 0
        [HideInInspector] _FordGardenOffset ("Bare facade UV offset", Float) = 0
        [HideInInspector] _FordSurface ("Receiving surface", Float) = 0
        [HideInInspector] _FordBend ("Rooted leaf bend", Vector) = (0,0,0,0.03125)
        [HideInInspector] _FordSolidCover ("Solid foreground", Float) = 0
        [HideInInspector] _FordPaintOrigin ("Painted facade root", Vector) = (0,0,0,0)
        [NoScaleOffset] _FordJoinery ("Timber and stone", 2D) = "white" {}
        [HideInInspector] _FordRelief ("World geometry", Float) = 0
        [HideInInspector] _FordMirror ("World mirror", Float) = 1
        [HideInInspector] _FordSourceFrame ("Packed frame", Vector) = (0,0,1,1)
        [HideInInspector] _FordTrim ("Frame limits", Vector) = (0,0,1,1)
        _WorldToLight ("World to light UV", Vector) = (1,1,0,1)
        _LightResponse ("Reflected light", Range(0,1)) = 1
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "RenderPipeline"="UniversalPipeline" "CanUseSpriteAtlas"="True" "DisableBatching"="True" }
        Cull Off ZWrite [_FordDepthWrite] Blend SrcAlpha OneMinusSrcAlpha, One OneMinusSrcAlpha
        Pass
        {
            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex Vert
            #pragma fragment Frag
            #pragma multi_compile_instancing
            #pragma multi_compile_local_fragment _ FORD_CEL_DEPTH
            #if defined(SHADER_API_MOBILE)
                #pragma multi_compile_local _ FORD_DRAWING FORD_GARDEN FORD_BRIDGE_DECK
                #pragma multi_compile _ FORD_CAMERA_TURN
            #endif
            #include "Packages/com.unity.render-pipelines.universal/Shaders/2D/Include/Core2D.hlsl"
            struct Attributes { float3 positionOS : POSITION; float2 uv : TEXCOORD0; half4 color : COLOR; UNITY_VERTEX_INPUT_INSTANCE_ID };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; float2 lightUV : TEXCOORD1; float2 paintUV : TEXCOORD2; half4 color : COLOR; float2 localInk:TEXCOORD3; float2 groundUV:TEXCOORD4; };
            TEXTURE2D(_MainTex); SAMPLER(sampler_MainTex);
            TEXTURE2D(_FordNorthRail); TEXTURE2D(_FordSouthRail);
            TEXTURE2D(_FordLightFoot); SAMPLER(sampler_FordLightFoot);
            TEXTURE2D(_FordCelGlass); SAMPLER(sampler_FordCelGlass);
            TEXTURE2D(_FordLight); SAMPLER(sampler_FordLight);
            TEXTURE2D(_FordJoinery); SAMPLER(sampler_FordJoinery);
            TEXTURE2D(_FordOwners); SAMPLER(sampler_FordOwners);
            TEXTURE2D(_FordTravellerTex); SAMPLER(sampler_FordTravellerTex);
            TEXTURE2D(_FordTurnInk);
            TEXTURE2D(_FordTurnSite);
            TEXTURE2D(_FordTurnIndex);
            float4 _FordTurnPose, _FordTurnDelta;
            float4 _FordPoseAnchor, _FordPoseRect;
            float _FordPoseFlip;
            CBUFFER_START(UnityPerMaterial)
                float4 _WorldToLight, _FordTurnSize, _FordTurnLayout, _FordAtlasPhases;
                float4 _FordBend, _FordPaintOrigin, _FordSourceFrame, _FordTrim;
                float _FordRelief, _FordMirror, _FordGardenOffset, _FordUseCelGlass;
                float4 _MainTex_TexelSize, _FordCelSources, _FordFootBounds;
                float _FordUseLightFoot, _FordFootSign, _FordInkPass;
                float _LightResponse, _FordSurface, _FordSolidCover;
            CBUFFER_END
            // Shared by all sprite materials in the village, including newly animated frames.
            float4 _FordMapSize, _FordSky, _FordViewer, _FordAir, _FordStrike;
            float4 _FordEmitters[64], _FordTorches[16];
            float4 _FordWildLights[16], _FordViewAxes;
            int _FordTorchCount, _FordWildCount;
            float2 screenDelta(float2 d) { return float2(dot(d,_FordViewAxes.xy*float2(1,-1)),dot(d,_FordViewAxes.yx)); }
            float2 lightCoord(float2 mapPixel) { return float2(mapPixel.x/_FordMapSize.x,1-mapPixel.y/_FordMapSize.y); }
            #include "FordTurnDrawings.hlsl"
            Varyings Vert(Attributes v)
            {
                UNITY_SETUP_INSTANCE_ID(v);
                SetUpSpriteInstanceProperties();
                Varyings o;
                if (insideTurn())
                    v.positionOS.xy += sign(v.positionOS.xy-_FordTurnLayout.xy)*(_FordTurnSize.z/32);
                float2 flip = unity_SpriteProps.xy;
                half4 tint = unity_SpriteColor;
                #if defined(SHADER_API_MOBILE)
                // SpriteRenderer flip values are signs. A missing per-sprite property
                // on the unbatched path mustn't collapse the entire quad to its pivot.
                if (all(flip == 0)) { flip = 1; tint = 1; }
                #endif
                float3 local = UnityFlipSprite(v.positionOS, flip);
                float3 anchor = TransformObjectToWorld(float3(0,0,0));
                float3 world = TransformObjectToWorld(local);
                if (_FordBend.x != 0)
                {
                    float height = local.y / _FordBend.w + _FordBend.y;
                    world.xy += _FordViewAxes.xy * _FordBend.x * _FordBend.w * saturate(height * _FordBend.z);
                }
                o.localInk=v.uv;
                o.groundUV=world.xy*_WorldToLight.xy+_WorldToLight.zw;
                if (_FordRelief>.5)
                {
                    float2 foot=anchor.xy+v.positionOS.xy*float2(_FordMirror,1);
                    float2 mapFoot=foot*float2(32,-32);
                    world.xy=foot+float2(-_FordViewAxes.y,_FordViewAxes.x)*v.positionOS.z;
                    world.z=-.001*(dot(mapFoot,_FordViewAxes.yx)+v.positionOS.z*.08);
                    o.groundUV=foot*_WorldToLight.xy+_WorldToLight.zw;
                }
                o.positionCS = TransformWorldToHClip(world);
                o.uv = v.uv;
                o.lightUV = world.xy * _WorldToLight.xy + _WorldToLight.zw;
                o.paintUV = (lerp(anchor.xy,_FordPaintOrigin.xy,_FordPaintOrigin.z) + local.xy) * _WorldToLight.xy + _WorldToLight.zw;
                o.color = tint * v.color;
                if (_FordRelief>.5)
                {
                    o.uv=(v.uv+_FordSourceFrame.xy)*_FordSourceFrame.zw;
                    o.paintUV=(anchor.xy+v.uv*float2(_FordMirror,1)/32)*_WorldToLight.xy+_WorldToLight.zw;
                    o.color=v.color;
                }
                return o;
            }
            float flameSwitch(float threshold)
            {
                return smoothstep(threshold - .14, threshold + .14, _FordSky.w);
            }

            // Project the traveller's feet, shoulders and head away from each nearby light.
            // Only the energy from the obstructed source is attenuated.
            float visibility(float2 pixel, float2 source)
            {
                if (_FordSurface != 1) return 1;
                float2 axis = _FordViewer.xy - source;
                float d = length(axis);
                axis /= max(d, 1.0);
                float2 offset = pixel - _FordViewer.xy;
                float u = dot(offset, axis) / clamp(11 + d * .50, 13, 34);
                float side = abs(dot(offset, float2(-axis.y, axis.x)));
                float width = lerp(2.5, 5.1, smoothstep(0, .4, u)) - 2 * smoothstep(.65, .92, u);
                float outline = (1 - smoothstep(width - .65, width + 1.1, side))
                    * smoothstep(-.10, .04, u) * (1 - smoothstep(.84, 1.03, u));
                return 1 - .82 * outline * (1 - smoothstep(40, 76, d)) * smoothstep(1, 4, d);
            }

            float staticPower(int id, float2 pixel)
            {
                float4 source = _FordEmitters[id];
                return flameSwitch(source.z) * visibility(pixel, source.xy);
            }

            float groundGrain(float2 cell)
            {
                float seed = frac(dot(cell, float2(.16529, .17369)));
                return frac(seed * (seed + 19.19) * 39.17) - .5;
            }

            float poseAlpha(float2 cell)
            {
                if (any(cell < _FordPoseRect.xy) || any(cell >= _FordPoseRect.zw)) return 0;
                return SAMPLE_TEXTURE2D_LOD(_FordTravellerTex, sampler_FordTravellerTex,
                    (cell + .5) * _FordPoseAnchor.zw, 0).a;
            }

            half3 hiddenRim(half3 foreground, float2 mapPosition)
            {
                float2 local = screenDelta(mapPosition - _FordViewer.xy) * float2(1, -1);
                local.x *= _FordPoseFlip;
                float2 cell = floor(local + _FordPoseAnchor.xy);
                if (poseAlpha(cell) < .5) return foreground;
                float lightSide = min(poseAlpha(cell + float2(-1, 0)), poseAlpha(cell + float2(0, 1)));
                float shadedSide = min(poseAlpha(cell + float2(1, 0)), poseAlpha(cell - float2(0, 1)));
                float edge = max(1 - lightSide, .66 * (1 - shadedSide));
                half3 dye = lerp(half3(.52, .39, .24), half3(.33, .42, .50), _FordSky.w);
                return lerp(foreground, dye, .022 + edge * .36);
            }

            half4 facadeGarden(Varyings i, half4 painted, inout TurnPixel stamp, inout float2 inkUV)
            {
                // Both cels come from the artist: the complete garden and the bare wall.
                // Transfer only a displaced sprig; vacated texels reveal the clean drawing.
                float2 mapPixelXY = float2(i.lightUV.x,1-i.lightUV.y)*_FordMapSize.xy;
                float2 stepTo = screenDelta(mapPixelXY-_FordViewer.xy);
                float contact = saturate(1-length(stepTo/float2(19,21)));
                float cycle = frac((_FordViewer.z + frac(_FordPaintOrigin.x*.47)*11)/13);
                float wind = smoothstep(0,.08,cycle)*(1-smoothstep(.10,.22,cycle));
                half4 rootSite = insideTurn() ? stamp.site : SAMPLE_TEXTURE2D(_FordLightFoot,sampler_FordLightFoot,i.uv);
                float localPhase = dot(floor((round(rootSite.rg*255)-128)/11), float2(.37,.18));
                float sway = wind*sin(30*cycle + localPhase)
                    + contact*sin(5*_FordViewer.z+localPhase) + .5*_FordAir.z*sin(3*_FordViewer.z+localPhase);
                int dx = -int(round(2*sway));
                if (dx==0) return painted;
                bool turning = insideTurn();
                float2 shifted = i.uv + float2(dx*_MainTex_TexelSize.x,0);
                float2 bare = float2(0,_FordGardenOffset);
                TurnPixel sprig=(TurnPixel)0;
                half4 moved, substrate;
                if (turning)
                {
                    sprig=turnPixel(i.uv,int2(dx,0),0);
                    moved=turnInk(sprig);
                    substrate=turnInk(turnPixel(i.uv,int2(dx,0),1));
                }
                else
                {
                    moved=SAMPLE_TEXTURE2D(_MainTex,sampler_MainTex,shifted);
                    substrate=SAMPLE_TEXTURE2D(_MainTex,sampler_MainTex,shifted+bare);
                }
                half4 difference = abs(moved-substrate);
                half changed = max(max(difference.r,difference.g),max(difference.b,difference.a));
                // Carry the selected stroke's support and glazing mask with its colour.
                // The cleared spot takes both colour and depth from the bare facade.
                if (changed>.002)
                {
                    stamp=sprig;
                    inkUV=shifted;
                    return moved;
                }
                inkUV=i.uv+bare;
                if (!turning) return SAMPLE_TEXTURE2D(_MainTex,sampler_MainTex,inkUV);
                stamp=turnPixel(i.uv,int2(0,0),1);
                return turnInk(stamp);
            }

            half4 Frag(Varyings i
                #ifdef FORD_CEL_DEPTH
                , out float deviceDepth : SV_Depth
                #endif
            ) : SV_Target
            {
                bool turning=insideTurn();
                TurnPixel pixelTurn=(TurnPixel)0;
                half4 ink;
                if (turning)
                {
                    int coverage=turnCoverage(i.uv);
                    int part=1<<max(0,int(_FordTurnSize.w));
                    if ((coverage & part)==0) discard;
                    if (_FordInkPass==2 && i.color.a==1 && (coverage & (part<<3))==0) discard;
                    pixelTurn=turnPixel(i.uv,int2(0,0),0);
                    ink=turnInk(pixelTurn);
                }
                else ink=SAMPLE_TEXTURE2D(_MainTex,sampler_MainTex,i.uv);
                // The bridge artwork includes the railings. Only their independently
                // depth-tested passes may paint these pixels above the walkable deck.
                if (isBridgeDeck())
                {
                    if (turning)
                    {
                        if ((pixelTurn.flags >> 1) != 0) discard;
                    }
                    else
                    {
                        half rail = max(SAMPLE_TEXTURE2D(_FordNorthRail,sampler_MainTex,i.uv).a,
                                        SAMPLE_TEXTURE2D(_FordSouthRail,sampler_MainTex,i.uv).a);
                        clip(.005-rail);
                    }
                }
                float2 inkUV=i.uv;
                if (isFacadeGarden()) ink = facadeGarden(i, ink, pixelTurn, inkUV);
                ink *= i.color;
                bool joinery=_FordRelief>.5 && i.localInk.x < -1000;
                if (_FordRelief>.5)
                {
                    if (joinery) ink=half4(SAMPLE_TEXTURE2D(_FordJoinery,sampler_FordJoinery,float2(-1024-i.localInk.x,i.localInk.y)).rgb*i.color.rgb,1);
                    else if (any(i.localInk < _FordTrim.xy) || any(i.localInk >= _FordTrim.zw)) discard;
                }
                clip(ink.a-.008);
                // Opaque paint establishes depth across the whole scene. Subpixel
                // coverage is composited afterwards against the actual distant paint.
                // Letting a nearly transparent edge write Z punches a hole in it.
                if (_FordInkPass==1 && ink.a<.999) discard;
                if (_FordInkPass==2 && ink.a>=.999) discard;
                float2 ground = i.groundUV;
                #ifdef FORD_CEL_DEPTH
                deviceDepth = i.positionCS.z;
                float surfaceDepth = 0;
                #endif
                if (hasDirectionalArt() && _FordUseLightFoot > .5)
                {
                    half4 site = turning ? pixelTurn.site : SAMPLE_TEXTURE2D(_FordLightFoot,sampler_FordLightFoot,inkUV);
                    float2 origin = _FordPaintOrigin.xy*float2(32,-32);
                    float2 orientation = float2(_FordFootSign,1);
                    float2 local = round(site.rg*255)-128;
                    if (site.a <= .5)
                    {
                        // A new brushstroke can extend beyond the captured shape.
                        // Receive the light of its nearest point on the ground.
                        float2 mapPixelXY = float2(ground.x,1-ground.y)*_FordMapSize.xy;
                        local = clamp((mapPixelXY-origin)*orientation,_FordFootBounds.xy,_FordFootBounds.zw);
                    }
                    float2 surface = origin + local*orientation;
                    ground = lightCoord(surface);
                    #ifdef FORD_CEL_DEPTH
                    // At a shared screen pixel, the surface whose foot projects
                    // farther towards the viewer occludes the other one. Express it
                    // in precisely the same world-Z units as people, plants and animals.
                    surfaceDepth = dot(surface,_FordViewAxes.yx);
                    float4 projected = TransformWorldToHClip(float3(_FordPaintOrigin.xy,-.001*surfaceDepth));
                    deviceDepth = projected.z / projected.w;
                    #if defined(SHADER_API_GLCORE) || defined(SHADER_API_GLES3)
                    deviceDepth = deviceDepth*.5+.5;
                    #endif
                    #endif
                }
                float2 pixel = floor(float2(ground.x, 1 - ground.y) * _FordMapSize.xy) + .5;
                half4 light = SAMPLE_TEXTURE2D(_FordLight, sampler_FordLight, ground);
                float4 owners = SAMPLE_TEXTURE2D(_FordOwners, sampler_FordOwners, ground);
                half3 color = ink.rgb * _FordSky.rgb;
                float warmInk = smoothstep(.035, .23, ink.r - ink.b) * smoothstep(.12, .45, ink.r);
                int glass = (int)round(SAMPLE_TEXTURE2D(_FordOwners, sampler_FordOwners, i.paintUV).a * 255);
                bool paintedGlass=hasDirectionalArt() && _FordUseCelGlass > .5;
                if (paintedGlass)
                {
                    half mask = turning ? (pixelTurn.flags&1) : SAMPLE_TEXTURE2D(_FordCelGlass, sampler_FordCelGlass, inkUV).a;
                    int a = (int)_FordCelSources.x, b = (int)_FordCelSources.y;
                    float2 da = _FordEmitters[a].xy-pixel, db = _FordEmitters[b].xy-pixel;
                    glass = mask > .5 ? (dot(da,da)<dot(db,db) ? a : b) : 0;
                }
                if (_FordSurface == 2 && !joinery && glass > 0)
                {
                    float lit = flameSwitch(_FordEmitters[glass].z);
                    float grey = dot(ink.rgb, half3(.24, .64, .12));
                    // Daylit glass reflects the sky; at night the original painted panes emit light.
                    half3 coldGlass = (.026 + grey * .22) * half3(.77, .92, 1.04) * _FordSky.rgb;
                    color = lerp(color, lerp(coldGlass, ink.rgb, lit), warmInk);
                }
                if (_FordSurface == 3) color = lerp(color, ink.rgb, warmInk * (paintedGlass ? (turning ? (pixelTurn.flags&1) : SAMPLE_TEXTURE2D(_FordCelGlass,sampler_FordCelGlass,inkUV).a) : 1));

                if (_FordSurface == 4) color = lerp(color, ink.rgb, smoothstep(.04,.14,ink.g-ink.r));
                if (_FordSurface == 5) color = lerp(color, ink.rgb, smoothstep(.14,.38,ink.g-ink.b));
                half3 incoming = 0;
                if (light.a > 0)
                {
                    int first = (int)round(owners.r * 255), second = (int)round(owners.g * 255);
                    float strength = lerp(staticPower(first, pixel), staticPower(second, pixel), owners.b);
                    incoming = light.rgb * light.a * strength;
                }
                [loop] for (int n=0;n<_FordWildCount;n++)
                {
                    float4 source=_FordWildLights[n];
                    float2 d=pixel-source.xy;
                    if(any(abs(d)>source.z)) continue;
                    float area=saturate(1-length(d)/source.z);
                    half3 pigment=source.w>0 ? half3(.27,.62,.47) : half3(.70,.64,.23);
                    incoming+=pigment*abs(source.w)*area*area;
                }
                [loop] for (int t = 0; t < _FordTorchCount; ++t)
                {
                    float4 torch = _FordTorches[t];
                    float2 displacement = pixel - torch.xy;
                    float radius = length(displacement * float2(1, 1.36)) / torch.z;
                    if (radius >= 1) continue;
                    // Two swells in the twelve 100 ms poses of the wick animation.
                    float pose = floor(frac((_FordViewer.z + torch.w) / 1.2) * 12);
                    float flicker = .96 + .045 * cos((pose - 2) * 1.047198) + .016 * cos((pose - 3) * .523599);
                    float grit = .6 * groundGrain(floor(pixel / 3)) + .4 * groundGrain(floor(pixel / 7));
                    float radial = saturate(1 - radius + grit * .092);
                    // Space the darkest palette steps closely so the spill fades into the dirt.
                    float band = floor(radial * sqrt(flicker) * 30 + .5) / 30;
                    float level = band * band;
                    incoming += half3(1, .40 + .12 * level, .092) * level
                        * visibility(pixel, torch.xy) * lerp(.32, 1.18, _FordSky.w);
                }
                if (_FordStrike.z > .001)
                {
                    float2 delta = pixel - _FordStrike.xy;
                    float reach = saturate(1 - length(delta) / 125);
                    incoming += half3(.49,.63,.91) * _FordStrike.z * (reach * reach * 2.7 + .18);
                    color += ink.rgb * half3(.62,.75,.96) * _FordStrike.z * (.33 + reach);
                }
                float rain = _FordAir.x + _FordAir.w;
                if (_FordSurface == 1 && rain > .001)
                {
                    float2 cell = floor(pixel / 15);
                    float seed = groundGrain(cell) + .5;
                    float life = frac(_FordViewer.z * .95 + seed * 7);
                    float2 d = fmod(pixel,15) - float2(3 + 8*seed, 5 + 5*frac(seed*13));
                    float ring = abs(length(d * float2(1,2)) - (1 + 3*life));
                    incoming += half3(.08,.13,.18)*rain*(1-smoothstep(.35,.95,ring))*(1-life)*step(.69,seed);
                }
                float reflectance = dot(ink.rgb, half3(.24, .64, .12));
                color += incoming * _LightResponse * (.53 + 2.15 * reflectance) * (1 - saturate(color));
                // Painted on the opaque foreground pixels. Normal Y sorting covers the rim
                // when the traveller is in front; holes in branches and low grass stay clear.
                bool inFront = true;
                #ifdef FORD_CEL_DEPTH
                inFront = surfaceDepth > dot(_FordViewer.xy,_FordViewAxes.yx);
                #endif
                if (inFront && _FordSolidCover > .5 && ink.a > .5)
                    color = hiddenRim(color, float2(i.lightUV.x, 1 - i.lightUV.y) * _FordMapSize.xy);
                return half4(color, ink.a);
            }
            ENDHLSL
        }
    }
}
