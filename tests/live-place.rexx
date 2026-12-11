/* Place a piece in the running Voxel window through its shared command queue. */
LET piece = VOXEL_PLACE('voxel-block-wood', 8, 0, 4, 1)
IF TYPEOF(piece) <> 'string' THEN EXIT 30
IF VOXEL_SET_ANIMATION('high') = false THEN EXIT 31
LET state = VOXEL_STATE()
IF state.animationLevel <> 'high' THEN EXIT 32
SAY 'Rexx placed wood in the live Voxel world'
