/* Restore a small island as a self-running RexxAE gameplay scenario. */
LET before = VOXEL_STATE()
LET startingPieces = LENGTH(before.pieces)

/* Lay a varied shoreline and a pond in the center of the island. */
DO x = -2 TO 2
  DO z = -1 TO 1
    LET style = 'voxel-block-grass'
    IF x = 0 AND z = 0 THEN LET style = 'voxel-block-water'
    IF x = 0 AND z = 1 THEN LET style = 'voxel-block-stone'
    LET ground = VOXEL_PLACE(style, x, 0, z, 1)
    IF TYPEOF(ground) <> 'string' THEN EXIT 10
  END
END

/* Replant the island and add a crossing, a path, and wildlife. */
LET oak = VOXEL_PLACE('voxel-tree-oak', -2, 1, -1, 1)
LET sakura = VOXEL_PLACE('voxel-tree-sakura', 2, 1, -1, 1)
LET flowers = VOXEL_PLACE('voxel-prop-flowers', -1, 1, 1, 1)
LET bridge = VOXEL_PLACE('voxel-prop-bridge', 0, 1, 0, 1)
LET stepping = VOXEL_PLACE('voxel-prop-stepping-stones', 1, 1, 1, 1)
LET chicken = VOXEL_PLACE('voxel-animal-chicken', -1, 1, -1, 1)
LET sheep = VOXEL_PLACE('voxel-animal-sheep', 1, 1, -1, 1)

IF TYPEOF(oak) <> 'string' THEN EXIT 11
IF TYPEOF(sakura) <> 'string' THEN EXIT 12
IF TYPEOF(flowers) <> 'string' THEN EXIT 13
IF TYPEOF(bridge) <> 'string' THEN EXIT 14
IF TYPEOF(stepping) <> 'string' THEN EXIT 15
IF TYPEOF(chicken) <> 'string' THEN EXIT 16
IF TYPEOF(sheep) <> 'string' THEN EXIT 17
IF VOXEL_SET_ANIMATION('high') = false THEN EXIT 18

LET restored = VOXEL_STATE()
IF LENGTH(restored.pieces) <> startingPieces + 22 THEN EXIT 19
IF restored.animationLevel <> 'high' THEN EXIT 20
SAY 'Island restoration complete: pond, crossing, trees, flowers, and wildlife restored.'
