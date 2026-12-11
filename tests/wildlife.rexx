/* A chicken walks onto the exposed block beneath a decorative bridge. */
LET grass = VOXEL_PLACE('voxel-block-grass', 0, 0, 0, 1)
LET water = VOXEL_PLACE('voxel-block-water', 1, 0, 0, 1)
LET bridge = VOXEL_PLACE('voxel-prop-bridge', 1, 1, 0, 1)
LET chicken = VOXEL_PLACE('voxel-animal-chicken', 0, 1, 0, 1)
DO tick = 1 TO 80
  LET advanced = VOXEL_ADVANCE(1)
  LET bird = VOXEL_ANIMAL(chicken)
  IF bird.walking = true THEN LEAVE
END
IF bird.walking = false THEN EXIT 30
IF bird.destination.x <> 1 THEN EXIT 31
IF bird.destination.bottom <> 1 THEN EXIT 32
LET advanced = VOXEL_ADVANCE(23)
LET bird = VOXEL_ANIMAL(chicken)
IF bird.walking = true THEN EXIT 33
IF bird.pecking = false THEN EXIT 34
IF bird.position.x <> 1 THEN EXIT 35
SAY 'Scripted chicken walked onto an exposed block beneath the bridge prop'
