/* Build and edit an island through the same game model as the window. */
LET grass = VOXEL_PLACE('voxel-block-grass', 0, 0, 0, 1)
LET stone = VOXEL_PLACE('voxel-block-stone', 1, 0, 0, 1)
LET oak = VOXEL_PLACE('voxel-tree-oak', 6, 0, 4, 1)
IF TYPEOF(grass) <> 'string' THEN EXIT 10
IF TYPEOF(stone) <> 'string' THEN EXIT 11
IF TYPEOF(oak) <> 'string' THEN EXIT 12
IF VOXEL_SELECT(grass, true) = false THEN EXIT 13
IF VOXEL_MOVE(0, 1, 0, 1) = false THEN EXIT 14
IF VOXEL_LOCK() = false THEN EXIT 15
IF VOXEL_SELECT(grass, false) = false THEN EXIT 16
IF VOXEL_MOVE(0, 1, 0, 0) = true THEN EXIT 17
IF VOXEL_REMOVE() = true THEN EXIT 18
LET state = VOXEL_STATE()
IF LENGTH(state.pieces) <> 3 THEN EXIT 19
SAY 'Scripted island built'
