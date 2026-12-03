Shader "Actor/Ford/Night Weather"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite", 2D) = "white" {}
        [NoScaleOffset] _Lamplight ("Lantern spill", 2D) = "black" {}
        _PixelsPerUnit ("World resolution", Float) = 32
        _DriftClock ("Time", Float) = 0
        [HideInInspector] _OrbitWeather ("Orbiting camera", Float) = 0
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "RenderPipeline"="UniversalPipeline" }
        Cull Off ZWrite Off ZTest Always Blend SrcAlpha OneMinusSrcAlpha, One OneMinusSrcAlpha
        Pass
        {
            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex Vert
            #pragma fragment Frag
            #if defined(SHADER_API_MOBILE)
                #pragma multi_compile_local_fragment _ FORD_FLAT_WEATHER
            #endif
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            CBUFFER_START(UnityPerMaterial)
                float _PixelsPerUnit, _DriftClock, _OrbitWeather;
            CBUFFER_END
            TEXTURE2D(_Lamplight); SAMPLER(sampler_Lamplight);
            float4 _FordAir, _FordViewer, _FordStrike, _FordMapSize, _FordViewAxes;
            float4 _FordTorches[16];
            int _FordTorchCount;
            struct Input { float3 pos:POSITION; };
            struct Output { float4 pos:SV_POSITION; float2 pixel:TEXCOORD0; };
            Output Vert(Input v)
            {
                Output o; float3 world=TransformObjectToWorld(v.pos);
                o.pos=TransformWorldToHClip(world); o.pixel=world.xy*float2(_PixelsPerUnit,-_PixelsPerUnit); return o;
            }
            bool WorldWeather()
            {
                #if defined(FORD_FLAT_WEATHER)
                return true;
                #else
                return _OrbitWeather > .5;
                #endif
            }

            float2 skyAxes(float2 d) { return float2(dot(d,_FordViewAxes.xy*float2(1,-1)),dot(d,_FordViewAxes.yx)); }
            float hash(float2 p)
            {
                float3 a=frac(p.xyx*float3(.1031,.1030,.0973));
                a+=dot(a,a.yzx+33.33);return frac((a.x+a.y)*a.z);
            }
            float field(float2 p)
            {
                float2 i=floor(p), f=frac(p); f=f*f*(3-2*f);
                return lerp(lerp(hash(i),hash(i+float2(1,0)),f.x),lerp(hash(i+float2(0,1)),hash(i+1),f.x),f.y);
            }
            float rainMarks(float2 p,float t,float scale)
            {
                p/=scale;
                float2 q=float2(p.x+p.y*.31,p.y)-float2(0,t*86);
                float2 cell=floor(q/float2(11,20));
                float2 d=frac(q/float2(11,20))*float2(11,20);
                float pick=hash(cell);
                float2 start=float2(1+8*pick,2+9*hash(cell+27));
                return step(abs(d.x-start.x),.46)*step(start.y,d.y)*step(d.y,start.y+2+5*pick)*(.23+.65*pick);
            }
            float flurry(float2 p,float t,float scale)
            {
                p/=scale;
                float2 q=p-float2(t*30,t*13)+float2(3*sin(t*.9+p.y*.037),1.6*sin(p.x*.055-t));
                float2 cell=floor(q/11);
                float rnd=hash(cell);
                float2 d=frac(q/11)*11-float2(2+7*rnd,2+7*hash(cell+41));
                float grain=step(abs(d.y),.65)*step(abs(d.x),.57+.70*rnd);
                float wing=step(.64,rnd)*step(abs(d.x+.55),.61)*step(abs(d.y+.8),.64);
                float tail=step(.80,rnd)*step(abs(d.x+1.6),.7)*step(abs(d.y+.9),.55);
                return max(grain,max(wing*.82,tail*.44))*(.40+.58*rnd);
            }
            // Each cell owns a falling drop or flake. Its horizontal wind and landing point live
            // on the map. Only its height above that point projects up the screen as the view turns.
            float airborne(float2 p,float t,float spacing,float seed,bool isSnow)
            {
                float2 grid=p/spacing;
                float2 baseCell=floor(grid);
                float coverage=0;
                float2 wind=skyAxes(isSnow ? float2(.42,.08) : float2(-.21,.03));
                float2 fall=float2(0,.78)+wind;
                #if defined(SHADER_API_MOBILE)
                float steering=fall.x/fall.y;
                #endif
                [unroll] for(int y=0;y<=1;++y)
                {
                    float row=baseCell.y+y;
                    float stagger=hash(float2(row,seed));
                    float column=floor(grid.x-stagger);
                    [unroll] for(int x=0;x<=1;++x)
                    {
                        float2 id=float2(column+x,row);
                        float phase=t*(isSnow ? 14.0 : 88.0)/spacing+hash(id+seed);
                        float2 cycleKey=id+float2(seed,29*floor(phase));
                        float grain=hash(cycleKey);
                        float2 scatter=float2(grain,hash(cycleKey+19))-.5;
                        float2 local=skyAxes((grid-id-float2(stagger,0)-.44*scatter)*spacing);
                        float age=frac(phase);
                        local-=(age-.5)*fall*spacing;
                        if(isSnow)
                            local.x-=spacing*.095*sin(age*6.28+grain*6.28);
                        float2 pixel=floor(local+.5);
                        float mark;
                        if(isSnow)
                        {
                            float core=step(dot(pixel,pixel),grain>.76 ? 1.0 : .5);
                            #if defined(SHADER_API_MOBILE)
                            float2 flake=pixel+float2(1,0);
                            float wisp=step(dot(flake,flake),.25)*step(.39,grain);
                            #else
                            float wisp=step(length(pixel+float2(1,0)),.5)*step(.39,grain);
                            #endif
                            mark=max(core,wisp*.54);
                        }
                        else
                        {
                            #if defined(SHADER_API_MOBILE)
                            float across=pixel.x-pixel.y*steering;
                            #else
                            float across=pixel.x-pixel.y*fall.x/fall.y;
                            #endif
                            mark=step(abs(across),.56)*step(abs(pixel.y),1.65+2.9*grain);
                        }
                        #if defined(SHADER_API_MOBILE)
                        // Open air occupies most of the screen. Skip opacity and the fifth hash
                        // for groups of pixels outside the small footprint of a drop or flake.
                        [branch] if (mark <= 0) continue;
                        #endif
                        float life=saturate(min(age,1-age)*9);
                        coverage=max(coverage,mark*(.29+.65*grain)*life*step(.15,hash(cycleKey+71)));
                    }
                }
                return coverage;
            }
            float boltX(float up,float seed)
            {
                float stepId=floor(up/9);float bend=lerp(hash(float2(stepId,seed)),hash(float2(stepId+1,seed)),frac(up/9));
                return up*.24+(bend-.5)*min(10,up*.58)+sin(up*.112)*min(2.5,up*.22);
            }
            half4 Frag(Output i):SV_Target
            {
                float2 p=floor(i.pixel)+.5;float t=_DriftClock;
                float2 observerDelta=p-_FordViewer.xy;
                if (WorldWeather()) observerDelta=skyAxes(observerDelta);
                float dist=length((observerDelta+float2(0,12))*float2(1,1.05));
                float banks,threads;
                float2 bankPixel=p;
                if(WorldWeather())
                {
                    // Cool pockets of mist drift across the ground. Bend the long ribbons and
                    // cross them with a second grain, so they don't read as parallel roof lines.
                    float2 flow=p+float2(-t*7.5,t*1.1);
                    float eddy=field(flow/98.0+17);
                    bankPixel=float2(flow.x+.27*flow.y,flow.y-.19*flow.x);
                    bankPixel.y+=24*sin(bankPixel.x*.014+eddy*4.2);
                    banks=field(bankPixel/float2(82,36)+float2(0,eddy*.65));
                    float2 crossing=float2(bankPixel.x-.32*bankPixel.y,bankPixel.y+.30*bankPixel.x);
                    threads=field(crossing/float2(40,14)+float2(-t*.08,banks*1.15));
                }
                else
                {
                    banks=field(p/float2(76,24)+float2(-t*.15,t*.016));
                    threads=field(p/float2(29,9)+float2(-t*.20,banks*1.8));
                }
                float drift=saturate(banks*.68+threads*.32);
                float farFog=smoothstep(22,108,dist+26*(drift-.5));
                float rain=_FordAir.x+_FordAir.w;
                // Premultiplied pigment layers are combined once, so distant foliage loses contrast.
                float4 veil=0;
                float ribbon=smoothstep(.37,.72,.55*banks+.28*threads+.17*sin(bankPixel.y*.11+banks*4.5+t*.17));
                float mist=_FordAir.y*(.08+.75*farFog)*(.50+.34*drift+.32*ribbon);
                mist+=_FordAir.z*(.07+.60*farFog)*(.55+.57*drift);
                mist+=(_FordAir.x*.39+_FordAir.w*.64)*(.07+.93*farFog)*(.70+.38*drift);
                float3 fogDye=lerp(float3(.062,.080,.103),float3(.135,.158,.193),_FordAir.z);
                if (_FordAir.y+_FordAir.z>.001)
                {
                    float2 lightUV=float2(p.x/_FordMapSize.x,1-p.y/_FordMapSize.y);
                    float warmth=SAMPLE_TEXTURE2D(_Lamplight,sampler_Lamplight,lightUV).a*.55;
                    [loop] for (int iTorch=0;iTorch<_FordTorchCount;++iTorch)
                    {
                        float4 fire=_FordTorches[iTorch];
                        float spread=saturate(1-length((p-fire.xy)*float2(1,1.15))/(fire.z*.80));
                        warmth=max(warmth,spread*spread);
                    }
                    fogDye+=float3(.043,.051,.061)*ribbon*_FordAir.y;
                    fogDye+=float3(.22,.10,.026)*warmth*(_FordAir.y+_FordAir.z);
                }
                veil=float4(fogDye*mist,mist);
                float streak=0, snow=0;
                if (WorldWeather())
                {
                    if(rain>.001)
                    {
                        streak=(airborne(i.pixel,t,14,7,false)*.54+airborne(i.pixel,t*.83,19,43,false)*.58)*rain;
                        if(_FordAir.w>.001) streak+=airborne(i.pixel,t*1.17,12,73,false)*.27*_FordAir.w;
                    }
                    if(_FordAir.z>.001)
                        snow=(airborne(i.pixel,t,11,13,true)*.52+airborne(i.pixel,t*1.13,16,59,true)*.83)*_FordAir.z*(.68+.57*drift);
                }
                else
                {
                    float2 skyPixel=skyAxes(observerDelta)+_FordViewer.xy;
                    if (rain>.001) streak=(rainMarks(skyPixel,t,1)*.46+rainMarks(skyPixel+43,t*1.23,1.55)*.48)*rain;
                    if (_FordAir.w>.001) streak+=rainMarks(skyPixel+73,t*1.37,.85)*.24*_FordAir.w;
                    if (_FordAir.z>.001) snow=(flurry(skyPixel,t,.88)*.48+flurry(skyPixel+18,t*1.29,1.60)*.78)*_FordAir.z*(.68+.57*drift);
                }
                float ink=saturate(streak+snow);
                float3 particle=lerp(float3(.31,.40,.49),float3(.75,.81,.85),saturate(snow*2));
                veil.rgb=veil.rgb*(1-ink)+particle*ink;veil.a=veil.a*(1-ink)+ink;
                if (_FordStrike.z>.004)
                {
                    float2 rel=WorldWeather() ? floor(skyAxes(i.pixel-_FordStrike.xy))+.5 : skyAxes(p-_FordStrike.xy);
                    float up=-rel.y;
                    float mainLine=abs(rel.x-boltX(max(0,up),_FordStrike.w));
                    float forkStart=33;float forkUp=up-forkStart;
                    float branch=abs(rel.x-(boltX(forkStart,_FordStrike.w)-forkUp*.62+3*sin(forkUp*.3)));
                    if (forkUp<0 || forkUp>33) branch=500;
                    float gap=min(mainLine,branch+.35);
                    float bolt=(1-smoothstep(.52,1.75,gap))*step(0,up);
                    float nearGlow=exp(-dot(rel,rel)/210);
                    float spark=saturate(_FordStrike.z*(bolt*2.8+nearGlow*.50));
                    veil.rgb=veil.rgb*(1-spark)+float3(.76,.83,1)*spark;veil.a=veil.a*(1-spark)+spark;
                }
                return half4(veil.rgb/max(.0001,veil.a),veil.a);
            }
            ENDHLSL
        }
    }
}
