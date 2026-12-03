local file=assert(io.open(app.params.job, 'r'))
local job=json.decode(file:read('*a')); file:close()
for _,drawing in ipairs(job.drawings) do
  local sprite=Sprite(drawing.width,drawing.height,ColorMode.RGB)
  local pigment=sprite.layers[1]; pigment.name='Painted silhouette and volume'
  local retouch=sprite:newLayer(); retouch.name='Seams, nails and highlights'
  for frame=1,drawing.frameCount do
    if frame>1 then sprite:newEmptyFrame() end
    for _,layer in ipairs({pigment,retouch}) do
      local pass=layer==pigment and 'base' or 'detail'
      local filename=drawing.name..frame..'-'..pass..'.png'
      local ink=Image{fromFile=app.fs.joinPath(job.input,filename)}
      if frame==1 and layer:cel(1) then layer:cel(1).image=ink else sprite:newCel(layer,frame,ink,Point(0,0)) end
    end
  end
  for _,clip in ipairs(drawing.clips) do
    for frame=1,clip.count do sprite.frames[clip.start+frame].duration=clip.seconds end
    if clip.count>1 then sprite:newTag(clip.start+1,clip.start+clip.count).name=clip.name end
  end
  local ground=sprite:newSlice(Rectangle(0,0,drawing.width,drawing.height))
  ground.name='Ground anchor';ground.pivot=Point(drawing.pivotX,drawing.pivotY)
  sprite:saveAs(app.fs.joinPath(job.documents,drawing.name..'.aseprite'))
  local rows=math.ceil(drawing.frameCount/drawing.columns)
  local sheet=Image(drawing.width*drawing.columns,drawing.height*rows,ColorMode.RGB)
  for frame=1,drawing.frameCount do
    sheet:drawSprite(sprite,frame,Point(drawing.width*((frame-1)%drawing.columns),
      drawing.height*math.floor((frame-1)/drawing.columns)))
  end
  sheet:saveAs(app.fs.joinPath(job.output,drawing.name..'.png'))
  sprite:close()
end
