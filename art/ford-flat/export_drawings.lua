local file=assert(io.open(app.params.job,'r'));local job=json.decode(file:read('*a'));file:close()
for _,rec in ipairs(job.views) do
  local stem=rec.texture or rec.name
  local src=app.fs.joinPath(job.documents,stem..'.aseprite')
  local sheetFile=app.fs.joinPath(job.sheets,stem..'.png')
  local w,h=rec.width,rec.height
  local phases=rec.phases or 1
  if job.mode=='assemble' then
    local sprite=Sprite(w,h,ColorMode.RGB)
    local plate=Image{fromFile=sheetFile}
    assert(plate.width==4*w and plate.height==h*phases*2)
    for frame=2,phases*8 do sprite:newEmptyFrame() end
    local sheets={}
    if type(job.layers)=='string' then
      local guide=sprite.layers[1];guide.name='Construction reference';guide.isVisible=false
      local base=sprite:newLayer();base.name='Village underpainting'
      local finish=sprite:newLayer();finish.name='Registered pigment and edge ink'
      for _,pair in ipairs({{guide,'model'},{base,'base'},{finish,'finish'}}) do
        local im=Image{fromFile=app.fs.joinPath(job.layers,stem..'-'..pair[2]..'.png')}
        assert(im.width==plate.width and im.height==plate.height)
        table.insert(sheets,{pair[1],im})
      end
    else
      local body=sprite.layers[1];body.name='Village drawing';table.insert(sheets,{body,plate})
    end
    local retouch=sprite:newLayer();retouch.name='Artist retouch'
    for angle=0,7 do
      for phase=0,phases-1 do
        local frame=angle*phases+phase+1
        for _,pair in ipairs(sheets) do
          local cell=Image(w,h,ColorMode.RGB)
          cell:drawImage(pair[2],Point(-w*(angle%4),-h*(phase*2+math.floor(angle/4))))
          local layer=pair[1]
          if frame==1 and layer:cel(1) then layer:cel(1).image=cell else sprite:newCel(layer,frame,cell,Point(0,0)) end
        end
        sprite.frames[frame].duration=rec.secondsPerPhase or .14
      end
      sprite:newTag(angle*phases+1,(angle+1)*phases).name=string.format('%03d deg',angle*45)
    end
    local slice=sprite:newSlice(Rectangle(0,0,w,h));slice.name='Ground anchor';slice.pivot=Point(rec.pivotX,rec.pivotY)
    sprite:saveAs(app.fs.joinPath(job.stage,stem..'.aseprite'));sprite:close()
  else
    local sprite=assert(app.open(src));assert(sprite.width==w and sprite.height==h and #sprite.frames==8*phases,src)
    local plate=Image(w*4,h*phases*2,ColorMode.RGB)
    for angle=0,7 do for phase=0,phases-1 do
      plate:drawSprite(sprite,angle*phases+phase+1,Point(w*(angle%4),h*(phase*2+math.floor(angle/4))))
    end end
    plate:saveAs(app.fs.joinPath(job.stage,stem..'.png'));sprite:close()
  end
end
