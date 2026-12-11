/* Free gameplay placement must preserve intentional card overlaps. */
LET ground = VOXEL_PLACE('voxel-block-grass', 2, 0, -3, 1)
LET overlay = VOXEL_PLACE('voxel-prop-flowers', 2, 0, -3, 1)
IF TYPEOF(ground) <> 'string' THEN EXIT 10
IF TYPEOF(overlay) <> 'string' THEN EXIT 11
LET state = VOXEL_STATE()
IF LENGTH(state.pieces) <> 2 THEN EXIT 12
SAY 'Overlapping gameplay placement preserved'
