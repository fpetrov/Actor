#include "UnityCG.cginc"
#include "../FordOrbitHearths.cginc"
#ifdef ORBIT_FORWARD
    #include "AutoLight.cginc"
#endif

sampler2D _MainTex;
float4 _MainTex_TexelSize;
sampler2D _BridgeShadow;
float _SurfaceKind;

struct appdataOrbit
{
    float4 vertex : POSITION;
    float3 normal : NORMAL;
    float2 uv : TEXCOORD0;
    float2 growth : TEXCOORD1;
    float2 canopy : TEXCOORD2;
    fixed4 color : COLOR;
};

struct orbitInk
{
    float4 pos : SV_POSITION;
    float2 uv : TEXCOORD0;
    float3 world : TEXCOORD1;
    float3 normal : TEXCOORD2;
    fixed4 color : COLOR;
    #ifdef ORBIT_FORWARD
        SHADOW_COORDS(3)
    #endif
};

orbitInk OrbitVert(appdataOrbit v)
{
    orbitInk o;
    o.world = mul(unity_ObjectToWorld, v.vertex).xyz;
    float3 paintedPosition = o.world;
    o.normal = UnityObjectToWorldNormal(v.normal);
    if (_SurfaceKind > .5 && _SurfaceKind < 1.5)
    {
        o.world.y += v.canopy.y;
        o.normal = 0;
        float2 root = o.world.xz;
        float gust = saturate(.18 + .65 * sin(_Time.y*.73 + root.x*.21 + root.y*.13));
        v.canopy.x += v.growth.x * gust * sin(_Time.y*1.83 + root.x*.48 + root.y*.65 + v.growth.y*.81);
        paintedPosition += UNITY_MATRIX_I_V._m00_m10_m20 * v.canopy.x + UNITY_MATRIX_I_V._m01_m11_m21 * v.canopy.y;
    }
    o.pos = UnityWorldToClipPos(paintedPosition);
    o.color = v.color;
    o.uv = v.uv;
    #ifdef ORBIT_FORWARD
        TRANSFER_SHADOW(o);
    #endif
    return o;
}

float inkHash(float2 p)
{
    float3 a = frac(p.xyx * .1031);
    a += dot(a, a.yzx + 33.33);
    return frac((a.x + a.y) * a.z);
}

half3 fromPaint(half3 rgb)
{
    #ifndef UNITY_COLORSPACE_GAMMA
        return GammaToLinearSpace(rgb);
    #else
        return rgb;
    #endif
}

half3 brook(float3 world)
{
    float2 p = floor(world.xz * 23.) / 23.;
    float tick = floor(_Time.y * 7.) / 7.;
    float mid = 11.82 + .95*sin((p.y+1.5)*.16) + .48*sin((p.y+1.5)*.42);
    float radius = 1.55 + .21*sin((p.y+1.5)*.31) + .10*cos(p.y*.79);
    float depth = radius - abs(p.x-mid);
    float waveBand = p.y*5.2 + .25*sin(p.x*4.2 + p.y*.46) - tick*.40;
    float row = floor(waveBand);
    float seed = inkHash(float2(row,17));
    float segment = p.x * 1.85 + row*.854 + .21*sin(tick*1.6+seed*13.);
    float stroke = step(.79, frac(waveBand)) * step(frac(segment), .16 + seed*.24) *
                   step(.42,inkHash(float2(floor(segment),row)));
    float shoreChip = inkHash(floor(p*float2(5,8)));
    float shoreInk = step(depth, .045 + .090*shoreChip) * step(.13,shoreChip);
    float shadow = tex2D(_BridgeShadow,(p-float2(7,-5))*float2(.1,.125)).r;
    half3 c = lerp(half3(.116,.136,.202),half3(.229,.250,.299),saturate(1.0-depth/1.28));
    c += (step(.65,frac(waveBand*.50))-.37)*.011;
    c = lerp(c,half3(.323,.365,.424),stroke*(.61+.2*seed));
    c = lerp(c,half3(.446,.451,.470),shoreInk*.79);
    half3 ink = fromPaint(c * (1.0 - .30*shadow));
    // Only the raised ripple crests catch the bank-side brazier and the
    // carried lantern. The deeper water keeps its blue-violet reflection.
    return lerp(ink,FordOrbitLitInk(ink,world,float3(0,1,0)),stroke*.83);
}

// Close up, keep the painter's individual marks. At oblique angles or across the
// brook, mix two integer mip levels per village pixel to settle subpixel grain.
// The woodland uses an alpha-cut atlas and retains its original sharp silhouettes.
half4 groundPigment(float2 uv)
{
    float2 texel = uv * _MainTex_TexelSize.zw;
    float2 across = ddx(texel), down = ddy(texel);
    float level = max(0., .5*log2(max(1.,max(dot(across,across),dot(down,down)))) - .22);
    float base = floor(level);
    half4 coarser = tex2Dlod(_MainTex,float4(uv,0,base+1));
    return lerp(tex2Dlod(_MainTex,float4(uv,0,base)),coarser,frac(level));
}

fixed4 OrbitFrag(orbitInk i) : SV_Target
{
    if (_SurfaceKind > 1.5 && _SurfaceKind < 2.5)
        return fixed4(brook(i.world),1);
    fixed4 c = (_SurfaceKind < .5 || _SurfaceKind > 2.5) ? groundPigment(i.uv) : tex2D(_MainTex,i.uv);
    clip(c.a - .38);
    c.rgb *= i.color.rgb;
    if (_SurfaceKind < .5 || _SurfaceKind > 2.5)
    {
        float key = dot(normalize(i.normal), normalize(float3(-.48,.88,-.32)));
        half shade = _SurfaceKind < .5 ? saturate(.83 + .2*key) : .78+.24*key;
        if (_SurfaceKind > 2.5 && i.normal.y>.70 && i.world.y<.31)
        {
            float2 bridgeUV = (i.world.xz-float2(7,-5))*float2(.1,.125);
            shade *= 1.0 - .23*tex2D(_BridgeShadow,bridgeUV).g;
        }
        #ifdef ORBIT_FORWARD
            shade *= lerp(.80,1,SHADOW_ATTENUATION(i));
        #endif
        c.rgb *= shade;
    }
    return fixed4(FordOrbitLitInk(c.rgb,i.world,i.normal),1);
}
