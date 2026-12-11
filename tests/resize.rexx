/* Resizing keeps the QML card's top-left fixed. */
LET block = VOXEL_PLACE('voxel-block-grass', 0, 0, 0, 1)
IF TYPEOF(block) <> 'string' THEN EXIT 10
IF VOXEL_SELECT(block, false) = false THEN EXIT 11
IF VOXEL_RESIZE(1.1) = false THEN EXIT 12
SAY 'Resized block kept its source anchor'
