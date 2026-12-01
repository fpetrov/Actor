Shader "Actor/FordOrbit/Occluded traveller"
{
    Properties { [PerRendererData] _MainTex ("Ink", 2D) = "white" {} }
    SubShader
    {
        Tags { "Queue"="Transparent-10" "RenderType"="TransparentCutout" "CanUseSpriteAtlas"="True" }
        Cull Off
        CGINCLUDE
        #include "UnityCG.cginc"
        sampler2D _MainTex;
        float4 _MainTex_TexelSize;
        struct Vertex { float4 vertex : POSITION; float2 uv : TEXCOORD0; };
        struct Varying { float4 position : SV_POSITION; float2 uv : TEXCOORD0; };
        Varying vert(Vertex v)
        {
            Varying o;
            o.position = UnityObjectToClipPos(v.vertex);
            o.uv = v.uv;
            return o;
        }
        ENDCG
        Pass
        {
            ZTest Greater
            ZWrite Off
            Blend SrcAlpha OneMinusSrcAlpha
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            fixed4 frag(Varying i) : SV_Target
            {
                clip(tex2D(_MainTex, i.uv).a - .48);
                float2 texel = _MainTex_TexelSize.xy;
                float inside = min(min(tex2D(_MainTex, i.uv + float2(texel.x,0)).a,tex2D(_MainTex, i.uv - float2(texel.x,0)).a),
                                   min(tex2D(_MainTex, i.uv + float2(0,texel.y)).a,tex2D(_MainTex, i.uv - float2(0,texel.y)).a));
                clip(.48 - inside);
                return fixed4(.86, .70, .48, .42);
            }
            ENDCG
        }
    }
}
