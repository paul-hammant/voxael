/* A locked card resists direct edits but travels with its connected island. */
LET grass = VOXEL_PLACE('voxel-block-grass', 0, 0, 0, 1)
LET stone = VOXEL_PLACE('voxel-block-stone', 1, 0, 0, 1)
IF TYPEOF(grass) <> 'string' THEN EXIT 10
IF TYPEOF(stone) <> 'string' THEN EXIT 11
IF VOXEL_SELECT(grass, false) = false THEN EXIT 12
IF VOXEL_LOCK() = false THEN EXIT 13
IF VOXEL_MOVE(0, 1, 0, 0) = true THEN EXIT 14
IF VOXEL_REMOVE() = true THEN EXIT 15
IF VOXEL_SELECT(stone, true) = false THEN EXIT 16
IF VOXEL_MOVE(0, 1, 0, 0) = false THEN EXIT 17
LET lifted = VOXEL_STATE()
IF lifted.pieces.0.y <> 1 OR lifted.pieces.1.y <> 1 THEN EXIT 18
IF lifted.pieces.0.locked <> true THEN EXIT 19
IF VOXEL_REMOVE() = false THEN EXIT 20
LET removed = VOXEL_STATE()
IF LENGTH(removed.pieces) <> 0 THEN EXIT 21
SAY 'Locked piece moved with and was removed from its selected island'
