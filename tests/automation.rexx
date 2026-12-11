/* Exercise world automation state through RexxAE's shared gameplay API. */
LET piece = VOXEL_PLACE('voxel-block-stone', 3, 0, -2, 1)
IF TYPEOF(piece) <> 'string' THEN EXIT 10
IF VOXEL_SET_ANIMATION('high') = false THEN EXIT 11
LET before = VOXEL_STATE()
IF before.animationLevel <> 'high' THEN EXIT 12
IF LENGTH(before.pieces) <> 3 THEN EXIT 16
IF LENGTH(before.screens) <> 2 OR before.activeScreen <> 'Main' THEN EXIT 17
IF VOXEL_CLEAR() = false THEN EXIT 13
LET after = VOXEL_STATE()
IF LENGTH(after.pieces) <> 0 THEN EXIT 14
IF after.animationLevel <> 'high' THEN EXIT 15
IF LENGTH(after.screens) <> 2 OR after.activeScreen <> 'Main' THEN EXIT 18
IF VOXEL_NEXT_WORLD() = false THEN EXIT 19
LET remote = VOXEL_STATE()
IF remote.activeScreen <> 'Remote' OR LENGTH(remote.pieces) <> 0 THEN EXIT 20
IF VOXEL_NEXT_WORLD() = false THEN EXIT 21
LET returned = VOXEL_STATE()
IF returned.activeScreen <> 'Main' OR returned.animationLevel <> 'high' THEN EXIT 22
SAY 'Scripted clear preserved animation and screen state'
