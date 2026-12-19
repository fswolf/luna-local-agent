# Room textures

A small bedroom, about 4 x 5 m with a 2.6 m ceiling, for the portrait's 3D room mode.
Cosy, lived-in and warm at night. Lamp light, not daylight.

Put every file in `textures/`, using the names below. PNG, 1024 x 1024, unless a line says otherwise.
Seamless means the image tiles with no visible edges. Keep the lighting flat:
no baked shadows or highlights, because the 3D scene does the lighting.

| File | What | Seamless |
|---|---|---|
| floor_wood.png | warm mid-brown wooden floorboards, planks running one way | yes |
| wall.png | painted plaster wall, soft muted colour (dusty lavender or warm grey) | yes |
| ceiling.png | plain off-white plaster | yes |
| rug.png | round or rectangular woven rug, soft pattern, whole rug in frame | no |
| bed_sheet.png | plain cotton sheet, light colour | yes |
| blanket.png | knit or quilted blanket, a colour that goes with the wall | yes |
| pillow.png | pillow fabric that matches the sheet or blanket | yes |
| curtain.png | light curtain fabric, linen or cotton, a colour that goes with the wall | yes |
| chair_fabric.png | armchair upholstery, velvet or linen | yes |
| wood_furniture.png | darker stained wood for the bed frame, side table, door and window frame | yes |
| window_night.png | the view out of a window at night, soft city or trees, no frame (1536 x 1024) | no |

When the textures are in: open `room.blend`, go to the Text Editor, pick `apply_textures` and press Run.
It links every texture it finds and re-exports `room.glb`. Any missing ones keep a flat colour.

The picture frame on the wall shows the first image in `img/` (by file name), cropped to fill its 3:4 frame.
Any PNG, JPG or WebP works.

Optional, for later: matching `*_normal.png` normal maps for the floor, wall and fabrics.
