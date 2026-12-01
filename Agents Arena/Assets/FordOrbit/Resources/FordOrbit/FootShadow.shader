Shader "Actor/FordOrbit/Foot shadow"
{
    SubShader
    {
        Tags { "Queue"="Geometry+25" "RenderType"="Transparent" }
        ZWrite Off Cull Off Offset -1, -1
        Blend SrcAlpha OneMinusSrcAlpha
        Pass
        {
            CGPROGRAM
            #include "UnityCG.cginc"
            #pragma vertex vert_img
            #pragma fragment frag
            fixed4 frag(v2f_img i) : SV_Target
            {
                float2 grid = (floor(i.uv * float2(30,20)) + .5) / float2(30,20);
                float2 d = 2 * grid - 1;
                d.x -= d.y * .25;
                float r = dot(d,d);
                clip(1 - r);
                return fixed4(.12,.10,.14, r < .34 ? .41 : (r < .71 ? .29 : .15));
            }
            ENDCG
        }
    }
}
