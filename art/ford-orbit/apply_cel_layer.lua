local file = assert(io.open(app.params.job, "r"))
local job = json.decode(file:read("*a"))
file:close()

for _, row in ipairs(job.rows) do
  local sprite = assert(app.open(row.source))
  local plate = Image{fromFile=row.sheet}
  local w, h = sprite.width, sprite.height
  assert(#sprite.frames == 8 and plate.width == 4*w and plate.height == 2*h, row.source)
  local layer, retouch, anchor
  for _, existing in ipairs(sprite.layers) do
    if existing.name == job.layer then layer = existing end
    if existing.name == "Retouch" then retouch = existing end
    if existing.name == job.below then anchor = existing end
  end
  assert(not layer or job.replace, "Layer already exists: "..job.layer)
  assert(job.below == "" or anchor, "No layer named "..job.below)
  app.transaction(function()
    if layer then sprite:deleteLayer(layer) end
    layer = sprite:newLayer()
    layer.name = job.layer
    if anchor then layer.stackIndex = anchor.stackIndex
    elseif retouch then retouch.stackIndex = #sprite.layers end
    for frame = 1,8 do
      local cell = Image(w,h,ColorMode.RGB)
      cell:drawImage(plate,Point(-w*((frame-1)%4),-h*math.floor((frame-1)/4)))
      sprite:newCel(layer,frame,cell,Point(0,0))
    end
  end)
  sprite:saveAs(row.source)
  local atlas = Image(w*4,h*2,ColorMode.RGB)
  for frame = 1,8 do
    atlas:drawSprite(sprite,frame,Point(w*((frame-1)%4),h*math.floor((frame-1)/4)))
  end
  atlas:saveAs(row.output)
  sprite:close()
end
