/* Service-style ID removal also works through RexxAE, even for a locked card. */
LET target = VOXEL_PLACE('voxel-block-stone', 3, 0, -2, 1)
LET survivor = VOXEL_PLACE('voxel-tree-oak', 5, 0, -2, 1)
IF VOXEL_SELECT(target, false) = false THEN EXIT 10
IF VOXEL_LOCK() = false THEN EXIT 11
IF VOXEL_REMOVE(target) = false THEN EXIT 12
LET state = VOXEL_STATE()
IF LENGTH(state.pieces) <> 1 THEN EXIT 13
IF VOXEL_REMOVE('missing-piece') <> false THEN EXIT 14
SAY 'RexxAE removed one locked piece by ID and preserved its neighbor'
