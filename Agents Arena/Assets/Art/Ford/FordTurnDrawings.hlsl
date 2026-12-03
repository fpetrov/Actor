// Registrations use map-native pixels: positive X east, positive Y south.
// Both donor cels look up the physical surface at the actual camera heading.
bool hasDirectionalArt()
{
#if defined(SHADER_API_MOBILE) && !(defined(FORD_DRAWING) || defined(FORD_GARDEN) || defined(FORD_BRIDGE_DECK))
    return false;
#else
    return true;
#endif
}

bool insideTurn()
{
#if defined(SHADER_API_MOBILE)
    #if defined(FORD_CAMERA_TURN)
        return hasDirectionalArt();
    #else
        return false;
    #endif
#else
    return _FordTurnSize.x > 0 && _FordTurnPose.z > 0;
#endif
}

bool isBridgeDeck()
{
#if !defined(SHADER_API_MOBILE)
    return _FordTurnSize.w < 0;
#elif defined(FORD_BRIDGE_DECK)
    return true;
#else
    return false;
#endif
}

bool isFacadeGarden()
{
#if !defined(SHADER_API_MOBILE)
    return _FordGardenOffset != 0;
#elif defined(FORD_GARDEN)
    return true;
#else
    return false;
#endif
}

struct TurnPixel
{
    half4 ink;
    half4 site;
    int flags;
};

float4 turnEntry(int2 texel,int page)
{
    if (any(texel<0) || any(texel>=int2(_FordTurnSize.xy+2*_FordTurnSize.z)))
        return float4(0,0,0,56.0/255.0); // transparent tile, including both rails
    int2 grid=int2(_FordTurnLayout.zw);
    int idx=(page*grid.y+texel.y/8)*grid.x+texel.x/8;
    return LOAD_TEXTURE2D(_FordTurnIndex,int2(idx&1023,idx>>10));
}

int2 turnAddress(int2 texel,int page)
{
    int3 bytes=int3(round(turnEntry(texel,page).rgb*255));
    int tile=bytes.x+(bytes.y<<8)+(bytes.z<<16);
    return int2((tile&127)*8+(texel.x&7),(tile>>7)*8+(texel.y&7));
}

int2 turnPages(int phase)
{
    int direction=_FordFootSign<0 ? -1 : 1;
    int tick=int(_FordTurnPose.x);
    return phase*128+(direction*int2(tick,tick+1)&127);
}

// Each flag conservatively covers both inverse warps, filtering, and (for
// facades) leaf sway. It only skips paint the original pass would discard.
int turnCoverage(float2 uv)
{
    float2 cell=float2(uv.x,1-uv.y)*_MainTex_TexelSize.zw/_FordTurnSize.xy;
    int2 texel=int2(floor(frac(cell)*(_FordTurnSize.xy+2*_FordTurnSize.z)));
    int2 pages=turnPages(int(floor(cell.y)*_FordAtlasPhases.x));
    int a=int(round(turnEntry(texel,pages.x).a*255));
    int b=int(round(turnEntry(texel,pages.y).a*255));
    return a|b;
}

float2 sourceTexel(float2 target,int page,float2 change)
{
    if (all(change==0)) return target;
    float2 guess=target;
    // Opaque surfaces and their narrow transparent apron both carry registration.
    // The second sample corrects the first estimate on a sloping roof or wheel.
    #if defined(SHADER_API_MOBILE)
    [loop]
    #else
    [unroll]
    #endif
    for (int i=0;i<2;i++)
    {
        int2 texel=int2(floor(guess));
        float4 site=LOAD_TEXTURE2D(_FordTurnSite,turnAddress(texel,page));
        if (site.a<=0 && site.b<.49) break;
        float2 ground=round(site.rg*255)-128;
        float2 displacement=float2(change.x*ground.x-change.y*ground.y,
                                   change.y*ground.x+change.x*ground.y);
        guess=target-displacement;
        if (all(int2(floor(guess))==texel)) break;
    }
    return guess;
}

TurnPixel turnSample(int2 texel,int page)
{
    TurnPixel stamp=(TurnPixel)0;
    int2 address=turnAddress(texel,page);
    stamp.site=LOAD_TEXTURE2D(_FordTurnSite,address);
    stamp.flags=int(round(stamp.site.b*255)) & 7;
    int rail=stamp.flags>>1;
    if ((_FordTurnSize.w>0 && rail!=int(_FordTurnSize.w)) || (_FordTurnSize.w<0 && rail!=0))
        return stamp;
    stamp.ink=LOAD_TEXTURE2D(_FordTurnInk,address);
    return stamp;
}

void addTurnSample(inout TurnPixel total,inout half strongest,TurnPixel s,half weight)
{
    half coverage=weight*s.ink.a;
    total.ink+=half4(s.ink.rgb,1)*coverage;
    // One actual surface supplies both its ground registration and its material ID.
    if (coverage>strongest)
    {
        total.site=s.site;
        total.flags=s.flags;
        strongest=coverage;
    }
}

TurnPixel sampleTurnCel(float2 target,int page,float2 change,float2 filterWidth)
{
    float2 src=sourceTexel(target,page,change)-.5;
    int2 texel=int2(floor(src));
    float2 w=saturate((frac(src)-.5)/filterWidth+.5);
    // Box-filter just the footprint of a display pixel at a painted texel edge.
    // Interior texels keep their solid original colour at every zoom.
    TurnPixel pixel=(TurnPixel)0;
    half strongest=0;
    #if defined(SHADER_API_MOBILE)
    // Keep one copy of the page-table lookup and pigment gather on mobile.
    // The traversal order also determines which physical surface wins tied weights.
    [loop] for (int tap=0;tap<4;tap++)
    {
        int2 at=int2(tap & 1,tap >> 1);
        float2 weight=lerp(1-w,w,float2(at));
        if (all(weight>0)) addTurnSample(pixel,strongest,turnSample(texel+at,page),weight.x*weight.y);
    }
    #else
    if(w.x<1 && w.y<1) addTurnSample(pixel,strongest,turnSample(texel,page),(1-w.x)*(1-w.y));
    if(w.x>0 && w.y<1) addTurnSample(pixel,strongest,turnSample(texel+int2(1,0),page),w.x*(1-w.y));
    if(w.x<1 && w.y>0) addTurnSample(pixel,strongest,turnSample(texel+int2(0,1),page),(1-w.x)*w.y);
    if(w.x>0 && w.y>0) addTurnSample(pixel,strongest,turnSample(texel+int2(1,1),page),w.x*w.y);
    #endif
    return pixel;
}

float2 turnFilterWidth(float2 native, float2 padded)
{
    return max(.0001,min(1,fwidth(native)*padded/_FordTurnSize.xy)*_FordTurnPose.w);
}

TurnPixel turnPixel(float2 uv,int2 offset,int phaseOffset,float2 filterWidth)
{
    float2 native=float2(uv.x,1-uv.y)*_MainTex_TexelSize.zw;
    float2 cell=native/_FordTurnSize.xy;
    int phase=int(floor(cell.y)*_FordAtlasPhases.x)+phaseOffset;
    if (phase<0 || phase>=int(_FordAtlasPhases.y)) return (TurnPixel)0;
    float2 padded=_FordTurnSize.xy+2*_FordTurnSize.z;
    float2 target=frac(cell)*padded+offset;
    #if !defined(SHADER_API_MOBILE)
    filterWidth=turnFilterWidth(native,padded);
    #endif
    int direction=_FordFootSign<0 ? -1 : 1;
    float t=_FordTurnPose.y;
    int2 pages=turnPages(phase);
    float2 orientation=float2(1,direction);
    #if defined(SHADER_API_MOBILE)
    TurnPixel a=(TurnPixel)0,b=(TurnPixel)0;
    int donorCount=t==0 ? 1 : 2;
    [loop] for (int donor=0;donor<donorCount;donor++)
    {
        int page=donor==0 ? pages.x : pages.y;
        float2 delta=donor==0 ? _FordTurnDelta.xy : _FordTurnDelta.zw;
        TurnPixel pigment=sampleTurnCel(target,page,delta*orientation,filterWidth);
        if (donor==0) a=pigment;
        else b=pigment;
    }
    #else
    TurnPixel a=sampleTurnCel(target,pages.x,_FordTurnDelta.xy*orientation,filterWidth);
    #endif
    if (t==0)
    {
        a.ink.rgb/=max(.0001,a.ink.a);
        return a;
    }
    #if !defined(SHADER_API_MOBILE)
    TurnPixel b=sampleTurnCel(target,pages.y,_FordTurnDelta.zw*orientation,filterWidth);
    #endif
    TurnPixel result=a;
    float contributionA=(1-t)*a.ink.a, contributionB=t*b.ink.a;
    if(contributionB>contributionA) {result.site=b.site;result.flags=b.flags;}
    // Mix corresponding colours after motion compensation. At a disocclusion
    // take the nearer physical surface; interpolation cannot make two walls.
    if (a.ink.a>.98 && b.ink.a>.98)
    {
        float2 localDelta=(a.site.rg-b.site.rg)*255;
        float depthDelta=dot(localDelta,float2(_FordViewAxes.y*direction,_FordViewAxes.x));
        if(abs(depthDelta)>4)
        {
            float nearerB=step(depthDelta,0);
            t=lerp(t,nearerB,smoothstep(0,.28,min(t,1-t)));
            if(t>.5) { result.site=b.site;result.flags=b.flags; }
            else { result.site=a.site;result.flags=a.flags; }
        }
    }
    half4 pigment=lerp(a.ink,b.ink,t);
    result.ink=half4(pigment.rgb/max(.0001,pigment.a),pigment.a);
    return result;
}

half4 turnInk(TurnPixel pixel) { return pixel.ink; }
