Shader "Actor/Ford Orbit/Pasture Ink"
{
    Properties
    {
        _MainTex ("Original pixel painting", 2D) = "white" {}
        _BridgeShadow ("Timber cast on brook and deck", 2D) = "black" {}
        _SurfaceKind ("Soil, foliage, brook, timber", Float) = 0
    }
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" "RenderType"="TransparentCutout" "Queue"="AlphaTest" "DisableBatching"="True" }
        Cull Off ZWrite On
        Pass
        {
            Name "Paint"
            Tags { "LightMode"="SRPDefaultUnlit" }
            CGPROGRAM
            #pragma target 3.0
            #pragma target 3.0
            #pragma vertex OrbitVert
            #pragma fragment OrbitFrag
            #include "FordOrbitPasture.cginc"
            ENDCG
        }
    }
    SubShader
    {
        Tags { "RenderType"="TransparentCutout" "Queue"="AlphaTest" "DisableBatching"="True" }
        Cull Off ZWrite On
        Pass
        {
            Name "Linen and earth"
            Tags { "LightMode"="ForwardBase" }
            CGPROGRAM
            #pragma target 3.0
            #pragma target 3.0
            #pragma vertex OrbitVert
            #pragma fragment OrbitFrag
            #pragma multi_compile_fwdbase
            #define ORBIT_FORWARD
            #include "FordOrbitPasture.cginc"
            ENDCG
        }
    }
}
