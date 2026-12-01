-- Aseprite finishing pass. Marks are painted directly into named, editable
-- cels; their position follows the real surface under the pencil. Existing
-- finishing work and the artist's Retouch layer are preserved on re-export.
local pc=app.pixelColor

local function blendPixel(image,x,y,source,r,g,b,t)
  local function value(a,v) return math.floor(a+(v-a)*t+.5) end
  image:drawPixel(x,y,pc.rgba(value(pc.rgbaR(source),r),value(pc.rgbaG(source),g),
                              value(pc.rgbaB(source),b),255))
end

local function dormerShade(x,y,z)
  -- A ray rising from the slate towards the evening sun meets the pitched
  -- overhang. Keeping the test in the roof's coordinates preserves the
  -- little purple hooked shadow even when the dormer's near cheek swaps.
  if z>-.23 or z< -1.5 or x<.01 or x>1.47 or math.abs(y-(3.375+.994*z))>.095 then return 0 end
  local deepest=0
  local ragged=.012*math.sin(math.floor(x*18)*2.7+math.floor(z*16))
  for k=1,21 do
    local t=k*.038
    local xx,yy,zz=x-.67*t,y+.82*t,z-.46*t
    local side=.415-math.abs(xx-.5)
    local edge=math.min(side,zz+1.43,-.39-zz)
    local cap=2.92-.96*math.abs(xx-.5)
    if edge>=ragged and yy<cap+.014 and yy>1.95 then
      deepest=math.max(deepest,math.min(edge+.03,cap-yy+.025))
    end
  end
  if deepest>.09 then return .43 elseif deepest>.035 then return .32 elseif deepest>0 then return .19 end
  return 0
end

local function addGlaze(sprite, row)
  local name,w,h,px,py=table.unpack(row)
  for _,layer in ipairs(sprite.layers) do if layer.name=="Final glaze" then return end end
  local surface=Image{fromFile=app.fs.joinPath(bake,name.."-Surface.png")}
  local layer=sprite:newLayer()
  layer.name="Final glaze"
  -- Leave a clear working layer above the glaze for corrections from the editor.
  for _,other in ipairs(sprite.layers) do
    if other.name=="Retouch" then other.stackIndex=#sprite.layers end
  end
  local pitch=math.rad(43)
  local localYaw=({["Dyers-House"]=10,["Market-Cart"]=-26,["Woodcutters-Shed"]=180})[name] or 0
  for frame=1,8 do
    local cel=Image(w,h,ColorMode.RGB)
    local source=Image(w,h,ColorMode.RGB)
    source:drawSprite(sprite,frame)
    local angle=math.rad((frame-1)*45-localYaw)
    local co,si=math.cos(angle),math.sin(angle)
    local ox=(frame-1)%4*2*w
    local oy=math.floor((frame-1)/4)*2*h
    local ringX=name=="Wayfarers-Inn" and -.145 or .675
    local ringZ=name=="Wayfarers-Inn" and -1.497 or -1.272
    local ringDist,ringPixel=999,nil
    for v=0,h-1 do for u=0,w-1 do
      local old=source:getPixel(u,v)
      if pc.rgbaA(old)>0 then
        -- Use a real covered supersample. Prefer its majority material at a
        -- shared edge so the pencil never strays onto the sky or a chimney.
        local samples,counts={},{}
        for i=0,3 do
          local rx,ry=u*2+i%2,v*2+math.floor(i/2)
          local pixel=surface:getPixel(ox+rx,oy+ry)
          if pc.rgbaA(pixel)>0 then
            local id=pc.rgbaB(pixel)
            samples[#samples+1]={pixel,rx,ry,id};counts[id]=(counts[id] or 0)+1
          end
        end
        local best=0; local sr=nil
        for _,s in ipairs(samples) do if counts[s[4]]>best then best=counts[s[4]];sr=s end end
        if sr then
          local sample,rx,ry,mat=table.unpack(sr)
          local depth=(pc.rgbaR(sample)*256+pc.rgbaG(sample))/65535*24-12
          local horizontal=(rx+.5-2*px)/52
          local up=(2*py-ry-.5)/52
          local ahead=up*math.sin(pitch)+depth*math.cos(pitch)
          local x,y,z=horizontal*co+ahead*si,up*math.cos(pitch)-depth*math.sin(pitch),
                      -horizontal*si+ahead*co
          if name=="Wayfarers-Inn" and mat==3 then
            local strength=dormerShade(x,y,z)
            if strength>0 then blendPixel(cel,u,v,old,38,32,49,strength) end
          end
          if (name=="Wayfarers-Inn" or name=="Dyers-House") and mat==7 then
            local delta=(x-ringX+.023)^2+(y-.826)^2+(z-ringZ)^2
            if delta<.006 and delta<ringDist then
              ringDist=delta; ringPixel={u,v,old}
            end
          end
          if name=="Dyers-House" then
            if (mat==13 or mat==22) and y>1.23 and z< -1.14 and x> -1.24 and x< -.115 then
              local fold=((x+1.225)/.218+.34*(z+1.548))%1
              if fold<.22 then blendPixel(cel,u,v,old,45,53,69,.49)
              elseif fold<.41 and z< -1.24 then blendPixel(cel,u,v,old,170,172,163,.41) end
              if z< -1.53 and y>1.28 and y<1.34 and fold>.56 and fold<.82 then
                blendPixel(cel,u,v,old,203,175,129,.63)
              end
            elseif (mat==12 or mat==13) and y<1.22 and z< -1.55 and x< -.90 then
              local centre=-1.48
              if x> -1.10 then centre=-1.02 elseif x> -1.355 then centre=-1.215 end
              local fold=x-centre+.018*math.sin((y-.65)*6)
              if fold<-.031 then blendPixel(cel,u,v,old,60,47,60,.39)
              elseif fold>-.011 and fold<.043 and y<1.11 then
                if mat==12 then blendPixel(cel,u,v,old,193,127,110,.45)
                else blendPixel(cel,u,v,old,164,175,168,.45) end
              end
            end
          elseif name=="Woodcutters-Shed" and mat==14 and z<-.40
              and math.abs(y-.18)<.048 and math.abs(x+.70)<.07 then
            blendPixel(cel,u,v,old,184,146,100,.57)
          elseif (name=="Inn-yard-fence" or name=="Coppice-fence") and mat~=14
              and math.abs(x)<.082 and math.abs(z)<.084 and math.abs(y-.58)<.032 then
            blendPixel(cel,u,v,old,142,121,102,.52)
          elseif name=="Reeves-bridge" and mat==25 and x< -3.10 and z<-.85 and y>.32 and y<.39 then
            blendPixel(cel,u,v,old,156,129,92,.47)
          elseif name=="Ford-Well" and mat==7 and y>1.20 and y<1.245 and x>.43 then
            blendPixel(cel,u,v,old,167,139,102,.49)
          elseif name=="Market-Cart" and mat==7 and math.abs(x)>.64 and math.abs(y-.42)<.039 and math.abs(z-.13)<.045 then
            blendPixel(cel,u,v,old,147,133,109,.53)
          end
        end
      end
    end end
    if ringPixel then blendPixel(cel,ringPixel[1],ringPixel[2],ringPixel[3],197,163,114,.87) end
    sprite:newCel(layer,frame,cel,Point(0,0))
  end
end
