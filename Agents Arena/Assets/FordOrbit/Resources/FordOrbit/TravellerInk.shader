Shader "Actor/FordOrbit/Traveller Ink"
{
    Properties { [PerRendererData] _MainTex ("Ink", 2D) = "white" {} }
    SubShader
    {
        Tags { "Queue"="AlphaTest+40" "RenderType"="TransparentCutout" "CanUseSpriteAtlas"="True" "DisableBatching"="True" }
        Cull Off
        CGINCLUDE
        #include "UnityCG.cginc"
        #include "FordOrbitHearths.cginc"
        sampler2D _MainTex;
        struct Vertex { float4 vertex : POSITION; float2 uv : TEXCOORD0; };
        struct Varying { float4 position : SV_POSITION; float2 uv : TEXCOORD0; float3 grounded : TEXCOORD1; float localX : TEXCOORD2; };
        Varying vert(Vertex v)
        {
            Varying o;
            o.position = UnityObjectToClipPos(v.vertex);
            o.uv = v.uv;
            float3 right = unity_ObjectToWorld._m00_m10_m20;
            o.grounded = mul(unity_ObjectToWorld,float4(0,0,0,1)).xyz + float3(0,v.vertex.y,0) + right*v.vertex.x;
            o.localX = v.vertex.x;
            return o;
        }
        ENDCG
        Pass
        {
            ZWrite On
            CGPROGRAM
            #pragma target 3.0
            #pragma vertex vert
            #pragma fragment frag
            fixed4 frag(Varying i) : SV_Target
            {
                fixed4 texel = tex2D(_MainTex, i.uv);
                clip(texel.a - .48);
                // Bend the light over a rounded coat. The hand lantern sits below
                // the face; its original cel already contains the light on that hand.
                float side = clamp(i.localX/.38,-1.,1.);
                float3 towardEye = normalize(float3(_WorldSpaceCameraPos.x-i.grounded.x,0,_WorldSpaceCameraPos.z-i.grounded.z));
                float3 right = float3(-towardEye.z,0,towardEye.x);
                float3 normal = normalize(.64*towardEye + right*side + float3(0,.25,0));
                float heat = FordOrbitIncident(i.grounded,normal,.16);
                half3 paint = texel.rgb;
                #if !defined(UNITY_COLORSPACE_GAMMA)
                    paint = LinearToGammaSpace(paint);
                #endif
                float value = dot(paint,float3(.25,.55,.20));
                float raised = smoothstep(.070,.42,value);
                // Madder wool holds a purple-red shadow and warm skin takes a
                // soft catchlight. The very dark contour remains its original ink.
                float madder = smoothstep(.04,.21,paint.r-paint.g) * (1.-smoothstep(.018,.12,paint.g-paint.b));
                float receive = (.03 + .65*raised) * (1.-.46*madder);
                receive *= .72 + .28*abs(side);
                half3 shade = FordOrbitDuskPigment(texel.rgb,min(heat,1.32)*receive);
                return fixed4(shade,1);
            }
            ENDCG
        }
    }
}
