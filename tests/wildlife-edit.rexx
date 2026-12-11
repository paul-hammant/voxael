/* Selecting a walking animal must adopt its visible pose without a jump. */
LET grass = VOXEL_PLACE('voxel-block-grass', 0, 0, 0, 1)
LET water = VOXEL_PLACE('voxel-block-water', 1, 0, 0, 1)
LET chicken = VOXEL_PLACE('voxel-animal-chicken', 0, 1, 0, 1)
DO tick = 1 TO 80
  LET advanced = VOXEL_ADVANCE(1)
  LET bird = VOXEL_ANIMAL(chicken)
  IF bird.walking = true THEN LEAVE
END
IF bird.walking = false THEN EXIT 30
LET advanced = VOXEL_ADVANCE(10)
LET bird = VOXEL_ANIMAL(chicken)
IF bird.walking = false THEN EXIT 31
IF VOXEL_SELECT(chicken, false) = false THEN EXIT 33
LET bird = VOXEL_ANIMAL(chicken)
IF bird.walking = false THEN EXIT 34
LET advanced = VOXEL_ADVANCE(1)
LET bird = VOXEL_ANIMAL(chicken)
IF bird.walking = false THEN EXIT 35
IF VOXEL_MOVE(1, 0, 0, 0) = false THEN EXIT 36
LET bird = VOXEL_ANIMAL(chicken)
IF bird.walking = true THEN EXIT 37
IF bird.position.x < 0.9 THEN EXIT 38
IF bird.position.x > 2.1 THEN EXIT 39
IF bird.position.bottom < 1.2 THEN EXIT 40
SAY 'Scripted selection preserved the chicken hop; moving adopted its current pose'
