-- Vigil / Hearth. Every row has a 20x20 nine-slice, two 11x8
-- pointers and a 16x16 seal. The layered .aseprite is the master.
-- Only the explicit 'draw' operation creates a new document.
local src = assert(app.params.src)
local out = assert(app.params.out)
local px = app.pixelColor
local w,h = 48,80
local function color(rgb)
  return px.rgba(rgb >> 16, (rgb >> 8) & 255, rgb & 255, 255)
end

local rows = {
  -- face, turned edge, rim, gleam, seal highlight
  {'Talk',    0x392c2c,0x825441,0xcb945d,0xefc482,0xffe6ac},
  {'Whisper', 0x263536,0x475957,0x799780,0xaccea8,0xe0e8c3},
  {'Call',    0x46282b,0x953f32,0xd56b43,0xffac68,0xffdb92},
  {'Aside',   0x312e3e,0x56516b,0x96839b,0xc9b3bb,0xf1dcca}
}
-- Separate silhouettes keep each mode legible even without its tint.
local seals = {
  { -- speech dimples on a folded scrap
    '   ##########   ',
    '  #sssssrrrrr#  ',
    ' #sggggggggggr# ',
    ' #sggggggggggr# ',
    ' #gg##g##g##gr# ',
    ' #gg##g##g##gr# ',
    ' #gggggggggggr# ',
    ' #grrrrrrrrrrd# ',
    '  #dddrrrdddd#  ',
    '   ###grd####   ',
    '    #grd#       ',
    '    #rd#        ',
    '   #d##         ',
    '   ##           '},
  { -- a sprig lifted to the lips
    '           ###  ',
    '        ###gs#  ',
    '      ##rrggs#  ',
    '     #gggsggr#  ',
    '    #rsrsggrd#  ',
    '   #rsrrdgrd#   ',
    '   #rrgdrrd#    ',
    '  #rrgddrd##    ',
    '  #rgrdrd#      ',
    '  #grdd##    #  ',
    '  #gd##  #  #s# ',
    ' #gr#   #g#  #  ',
    ' #r#     #      ',
    ' ##             '},
  { -- a bent watch horn and breath marks
    '     #  #       ',
    '    #s# #g#  ## ',
    '  # #g#  #  #s# ',
    ' #g# #  ##   #  ',
    '  #   ##gg#     ',
    '    ##gg#rs#    ',
    '   #gg#drdg#    ',
    '   ##grrdrg#    ',
    '    #gdrdrd#    ',
    ' ## #grrrrd#    ',
    ' #s##rgrrd#     ',
    ' #grrrgrd#      ',
    '  #grrd##       ',
    '   ####         '},
  { -- brass clasp on a waxed pouch
    '      ####      ',
    '     #sggr#     ',
    '    #gg##dr#    ',
    '    #g#  #r#    ',
    '    #r#  #r#    ',
    '   ##########   ',
    '  #rsgggggggr#  ',
    '  #sgrr##rrgr#  ',
    '  #grr####rrd#  ',
    '  #grrr##rrrd#  ',
    '  #rrrd##drrd#  ',
    '  #rrrddddrrd#  ',
    '   #dddddddd#   ',
    '    ########    '}
}

local function draw()
  assert(not app.fs.isFile(src), 'Choose a new path so that artist edits are kept')
  local sheet = Sprite(w,h,ColorMode.RGB)
  local ink = sheet.layers[1]
  ink.name = 'Walnut ink'
  local function layer(name)
    local l = sheet:newLayer()
    l.name = name
    return l
  end
  local paper,trim,tails,marks = layer('Lining'),layer('Stitched rim'),layer('Folded tails'),layer('Four seals')
  local images = {}
  for _,l in ipairs{ink,paper,trim,tails,marks} do images[l] = Image(w,h,ColorMode.RGB) end
  for n,mode in ipairs(rows) do
    local y0 = (n-1)*20
    local c = {['#']=color(0x251e25), p=color(mode[2]), d=color(mode[3]),
               r=color(mode[4]), g=color(mode[5]), s=color(mode[6])}
    local function line(layer,x,u,y,key)
      for k=x,u do images[layer]:drawPixel(k,y+y0,assert(c[key])) end
    end
    local function stamp(layer,x,y,str)
      for i=1,#str do
        local ch = str:sub(i,i)
        if ch~=' ' then line(layer,x+i-1,x+i-1,y,ch) end
      end
    end
    for y=0,19 do
      local d=math.min(y,19-y)
      local k=(d==0 and 3) or (d==1 and 1) or (d==2 and 1) or 0
      line(ink,k,19-k,y,'#')
      if d>0 then
        line(paper,k+1,18-k,y,'p')
        local edge = y<10 and 'g' or 'd'
        if d==1 then
          line(trim,3,16,y,edge)
        else
          line(trim,k+1,k+1,y,'r')
          line(trim,18-k,18-k,y,'d')
        end
      end
    end
    -- Never stretch corner details through the centre pixel.
    stamp(trim,1,2,'drg')
    stamp(trim,15,2,'rrd')
    stamp(trim,2,3,'sg')
    stamp(trim,16,3,'d')
    stamp(trim,1,16,'dd')
    stamp(trim,2,17,'rd')
    stamp(trim,15,17,'drd')
    stamp(trim,2,18,'d')
    local tip={'ppppppppppp','rdpppppppdd','#rdpppppd#',' #rdpppd#','  #rppd#','   #rd#','    ##',''}
    for i,s in ipairs(tip) do
      stamp(tails,20,i-1,s)
      stamp(tails,20,17-i,s:gsub('d','r'))
    end
    for i,s in ipairs(seals[n]) do stamp(marks,32,i+2,s) end
    local cell=sheet:newSlice(Rectangle(0,y0,20,20))
    cell.name=mode[1]..' lining'
    cell.center=Rectangle(6,6,8,8)
    sheet:newSlice(Rectangle(32,y0+2,16,16)).name=mode[1]..' seal'
  end
  for _,l in ipairs{ink,paper,trim,tails,marks} do
    if l:cel(1) then l:cel(1).image=images[l] else sheet:newCel(l,1,images[l],Point(0,0)) end
  end
  layer('Artist retouch')
  sheet:saveAs(src)
  sheet:close()
end

local function export()
  local sheet=assert(app.open(src))
  assert(sheet.width==w and sheet.height==h and #sheet.frames==1)
  local plate=Image(w,h,ColorMode.RGB)
  plate:drawSprite(sheet,1)
  plate:saveAs(app.fs.joinPath(out,'Voices.png'))
  -- Match the two existing Hearth texture paths in OnGUI.
  local function linear(v)
    v=v/255
    return math.floor(.5+255*(v<=.04045 and v/12.92 or ((v+.055)/1.055)^2.4))
  end
  for at in plate:pixels() do
    local c=at()
    at(px.rgba(linear(px.rgbaR(c)),linear(px.rgbaG(c)),linear(px.rgbaB(c)),px.rgbaA(c)))
  end
  plate:saveAs(app.fs.joinPath(out,'VoicesLinear.png'))
  print('Vigil Voices '..#sheet.layers..' layers '..#sheet.slices..' slices')
  sheet:close()
end

if app.params.mode=='draw' then draw() else assert(app.params.mode=='export') end
export()
