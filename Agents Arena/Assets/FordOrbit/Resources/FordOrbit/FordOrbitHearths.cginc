#ifndef FORD_ORBIT_HEARTHS_INCLUDED
#define FORD_ORBIT_HEARTHS_INCLUDED

float4 _FordOrbitHandLight;
float4 _FordOrbitBraziers[3];       // wick xyz, current output
float4 _FordOrbitHouseLamps[2];     // actual lantern centres in world space
float4 _FordOrbitWindows[8];        // pane centre xyz, aperture scale
float4 _FordOrbitWindowNormals[8];
int _FordOrbitWindowCount;
int _FordOrbitLampCount;

float FordInkGrain(float3 cell)
{
    float3 f = frac(cell * float3(.1031,.11369,.0973));
    f += dot(f, f.yzx + 19.19);
    return frac((f.x + f.y) * f.z);
}

float FordLightSteps(float strength, float grain)
{
    return floor(saturate(strength) * 10.0 + .20 + grain * .60) * .10;
}

// A zero normal denotes a painted upright figure. Its light is rooted at its
// world position and height as the viewing card turns around that point.
float FordWick(float3 relative, float radius, float3 normal, float grain)
{
    float rr = dot(relative, relative);
    float fall = saturate(1.0 - rr / (radius * radius));
    float cosine = dot(-relative,normal) * rsqrt(max(.001,rr));
    float incidence = dot(normal,normal) < .1 ? .92 : .12 + .88*smoothstep(-.13,.79,cosine);
    return FordLightSteps(fall * fall * incidence,grain);
}

float FordCasement(float3 relative, float2 outward, float scale, float3 normal, float grain)
{
    float along = dot(relative.xz,outward);
    float across = dot(relative.xz,float2(outward.y,-outward.x));
    float below = max(0.,-relative.y);
    // The two halves of a mullioned pane cast distinct shafts across the
    // threshold. Width opens outward, while cold grain shows through their ends.
    float opening = scale * .46 + below*.36 + max(0.,along)*.31;
    float gap = saturate(1.0 - abs(across-.12*along) / opening);
    float bars = lerp(.49,1.,smoothstep(.024,.098,abs(across-.12*along)));
    float reach = saturate(1.0 - abs(along-.38*below) / (1.47*scale+.28*below));
    float height = saturate(1.0 - max(relative.y,0.) / (.56*scale));
    float shutter = smoothstep(-.14,.10,along);
    float face = dot(normal,normal) < .1 ? .90 : .65 + .35*saturate(normal.y);
    return FordLightSteps(gap * bars * reach * height * shutter * face,grain);
}

float FordOrbitIncident(float3 world, float3 normal, float carriedFraction)
{
    // Sampling on the village's painted texel grid keeps the light's broken
    // edges in the same place on a beam or cobble throughout a camera turn.
    float3 cell = floor(world*26.);
    float3 p = (cell+.5)/26.;
    float grain = FordInkGrain(cell);
    float heat = 0.;
    [unroll] for (int k=0;k<3;k++)
        heat += _FordOrbitBraziers[k].w * FordWick(p-_FordOrbitBraziers[k].xyz,2.75,normal,grain);
    [loop] for (int w=0;w<_FordOrbitWindowCount;w++)
        heat += .94 * FordCasement(p-_FordOrbitWindows[w].xyz, _FordOrbitWindowNormals[w].xz,
                                   _FordOrbitWindows[w].w,normal,grain);
    [loop] for (int l=0;l<_FordOrbitLampCount;l++)
        heat += .98 * FordWick(p-_FordOrbitHouseLamps[l].xyz,2.03,normal,grain);
    float3 hand = _FordOrbitHandLight.xyz + float3(0,.67,0);
    heat += .75 * carriedFraction * _FordOrbitHandLight.w * FordWick(p-hand,1.34,normal,grain);
    return min(heat,1.90);
}

half3 FordOrbitDuskPigment(half3 ink, float heat)
{
    #if defined(UNITY_COLORSPACE_GAMMA)
        return ink * half3(.94,.95,1.) * (1. + half3(.66,.31,.027)*heat) + half3(.108,.047,.010)*heat;
    #else
        return ink * half3(.87,.90,1.) * (1. + half3(1.71,.70,.065)*heat) + half3(.057,.019,.0028)*heat;
    #endif
}

half3 FordOrbitLitInk(half3 ink, float3 world, float3 normal)
{
    float heat = FordOrbitIncident(world,normal,1.);
    // Where the casement and street brazier overlap, retain the ink lines in
    // vertical timber and stone. The open ground still takes the full pool.
    float wall = step(.5,dot(normal,normal))*saturate(1.-abs(normal.y)*3.);
    heat -= wall*.45*max(heat-.76,0.);
    return FordOrbitDuskPigment(ink,heat);
}
#endif
