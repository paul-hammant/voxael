/* Build a small habitat in the open Voxel world. */
LET before = VOXEL_STATE()
LET startingPieces = LENGTH(before.pieces)

DO x = 0 TO 2
  DO z = 0 TO 1
    LET style = 'voxel-block-grass'
    IF x = 1 AND z = 1 THEN LET style = 'voxel-block-water'
    LET ground = VOXEL_PLACE(style, x, 0, z, 1)
    IF TYPEOF(ground) <> 'string' THEN EXIT 10
  END
END

LET oak = VOXEL_PLACE('voxel-tree-oak', 0, 1, 1, 1)
LET flowers = VOXEL_PLACE('voxel-prop-flowers', 2, 1, 1, 1)
LET bench = VOXEL_PLACE('voxel-prop-bench', 1, 1, 0, 1)
LET chicken = VOXEL_PLACE('voxel-animal-chicken', 0, 1, 0, 1)
LET fox = VOXEL_PLACE('voxel-animal-fox', 2, 1, 0, 1)

IF TYPEOF(oak) <> 'string' THEN EXIT 11
IF TYPEOF(flowers) <> 'string' THEN EXIT 12
IF TYPEOF(bench) <> 'string' THEN EXIT 13
IF TYPEOF(chicken) <> 'string' THEN EXIT 14
IF TYPEOF(fox) <> 'string' THEN EXIT 15
IF VOXEL_SET_ANIMATION('high') = false THEN EXIT 16

LET after = VOXEL_STATE()
IF LENGTH(after.pieces) <> startingPieces + 11 THEN EXIT 17
IF after.animationLevel <> 'high' THEN EXIT 18
SAY 'Wildlife sanctuary built: six ground blocks, three decorations, a chicken, and a fox.'
