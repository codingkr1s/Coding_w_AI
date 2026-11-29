# Requirements: Showcase Large — BlockWorld 2D

BlockWorld 2D is a browser-based, side-view sandbox game in a Minecraft-like pixel-art style. A single shared 128x64 world is generated from a configured seed and stored in SQLite; up to four players join by display name, walk, jump, mine, place blocks, craft simple items and light caves with torches. A Python WebSocket server is authoritative over blocks, inventory and crafting while each browser simulates its own movement for smooth 60 fps play, and world state plus per-player inventory and position survive refreshes and restarts. The sky shows a single sun, fluffy drifting clouds and a shared four-minute day/night cycle that darkens the surface at night; players build with dirt, stone, wood, planks, workbenches, torches, bricks, glass, sand and leaves through a 10-slot hotbar and a picture-based inventory overlay.

## User roles

- **Player**: A person who joins the shared world with a display name, moves around, mines and places blocks, crafts items and sees other connected players.

## Functional requirements

### REQ-1 Join world from start screen (must)

The system shall let a player enter the world from a start screen by submitting a display name.

Acceptance criteria:

- Given the game page is loaded, when the player types 'Alex' and presses Play, then the start screen is replaced by the world view and the player appears at the spawn point or their saved position.
- Given the world view is shown, when the player presses E, then the inventory and crafting overlay opens.

_Source: description, Q1, Q7_
### REQ-2 Validate display name (must)

The system shall accept only display names of 1 to 16 characters after trimming surrounding whitespace.

Acceptance criteria:

- Given the name field contains only spaces, when Play is pressed, then the message 'Enter a name of 1-16 characters.' is shown and no connection is opened.
- Given the name field contains 17 characters, when Play is pressed, then the message 'Enter a name of 1-16 characters.' is shown and no connection is opened.
- Given the name field contains '  Alex  ', when Play is pressed, then the name is trimmed to 'Alex' and the player joins.

_Source: Q1, assumption_
### REQ-3 Reject duplicate connected name (must)

The system shall reject a join when the submitted display name is already connected to the world.

Acceptance criteria:

- Given player 'Alex' is connected, when a second browser submits 'Alex', then the join is rejected and the message 'That name is already in use in this world.' is shown on the start screen.
- Given 'Alex' disconnects, when a new browser submits 'Alex', then the join succeeds.

_Source: Q1_
### REQ-4 Limit world to four players (must)

The system shall allow at most 4 players connected to the world at the same time.

Acceptance criteria:

- Given 4 players are connected, when a fifth player submits a name, then the join is rejected with the message 'This world is full (4 players).'
- Given 3 players are connected, when a fourth player joins, then the join succeeds.

_Source: Q1_
### REQ-5 Deterministic seeded world generation (must)

The system shall generate the world from a seed so that the same seed always produces the same block grid.

Acceptance criteria:

- Given the seed is 12345 and no blocks are stored, when the server starts, then the generated 128x64 grid is identical to the grid generated from seed 12345 on a previous run.
- Given two servers are started with different seeds, when both generate the world, then the resulting block grids differ.

_Source: Q3_
### REQ-6 Terrain composition (must)

The system shall generate a 128x64 side-view world containing sky, a rolling grass or sand surface, a dirt layer, stone below, trees, caves and an unminable bedrock bottom row.

Acceptance criteria:

- Given a freshly generated world, when the grid is inspected, then the top rows are air, grass or sand sits on dirt, dirt sits on stone, at least one tree and one cave exist, and the bottom row is bedrock.
- Given a freshly generated world, when the surface height of all 128 columns is measured, then the height varies by at least 2 blocks.

_Source: Q3, developer request_
### REQ-7 Render pixel-art world view (must)

The system shall render the world in a side view with a distinct code-drawn texture for each block type, drawing glass as a light blue see-through block with a white frame.

Acceptance criteria:

- Given the world is loaded, when a frame is rendered, then every visible block type is visually distinguishable.
- Given the player walks toward the right edge of the view and the camera is not yet at the world boundary, when the camera updates, then the view scrolls so the player stays within the central third of the screen; when the camera reaches the world boundary it stops and the player may move outside the central third.
- Given a glass block is rendered with sky behind it, when the block is drawn, then the sky or background is visible through the glass and a white frame outlines the block.

_Source: description, AI review, developer request_
### REQ-8 Walk left and right (must)

The system shall move the player horizontally while the left or right movement key is held.

Acceptance criteria:

- Given the player stands on solid ground, when the player holds D or the right arrow key, then the player moves right at a constant speed until the key is released.
- Given the player holds left and right at the same time, when a frame is simulated, then the player's horizontal position does not change.

_Source: description_
### REQ-9 Gravity and falling (must)

The system shall apply downward gravity to the player whenever no solid block supports them.

Acceptance criteria:

- Given the player is in the air with no block below, when frames are simulated, then the player's downward velocity increases and the player's vertical position decreases.

_Source: description_
### REQ-10 Jump from ground (must)

The system shall let the player jump upward only while standing on a solid block.

Acceptance criteria:

- Given the player stands on a solid block, when the player presses Space or W, then the player leaves the ground and moves upward.
- Given the player is in the air, when the player presses Space or W again, then no additional jump is applied.

_Source: description_
### REQ-11 Block collision (must)

The system shall prevent the player from moving through solid blocks.

Acceptance criteria:

- Given a solid block is directly to the player's right, when the player holds right, then the player stops at the block's edge and does not pass through it.
- Given the player falls onto a solid block, when the player lands, then the player rests on top of the block and vertical velocity becomes zero.

_Source: description_
### REQ-12 Client-side physics at 60 fps (must)

The system shall simulate the local player's physics in the browser at 60 updates per second.

Acceptance criteria:

- Given the game is running, when 1 second of play elapses, then approximately 60 physics updates have been applied to the local player.

_Source: Q2_
### REQ-13 Report position to server (must)

The system shall send the local player's position to the server at least 10 times per second.

Acceptance criteria:

- Given a connected player, when 1 second of play elapses, then the server has received at least 10 position messages from that player.

_Source: Q2_
### REQ-14 Validate reported positions (must)

The system shall reject a reported position that is outside the world, inside a solid block, or further from the last accepted position than the maximum speed allows.

Acceptance criteria:

- Given a client reports a position inside a solid block, when the server receives it, then the server rejects it and sends the last accepted position back to that client.
- Given a client reports a position outside the 128x64 grid, when the server receives it, then the server rejects it and sends the last accepted position back.
- Given a client reports a position 20 blocks away from the last accepted position within one message interval, when the server receives it, then the server rejects it and the client snaps back to the last accepted position.

_Source: Q2_
### REQ-15 Mine block within reach (must)

The system shall break a clicked minable block instantly when the block is within 5 blocks of the player.

Acceptance criteria:

- Given a player clicks a stone block whose centre is 3 blocks from the player's centre, when the click is processed, then the block becomes air for all players in the world.
- Given a player clicks a block whose centre is exactly 5 blocks away, when the click is processed, then the block is broken.

_Source: Q4_
### REQ-16 Reject mining out of reach (must)

The system shall reject a mining click on a block further than 5 blocks from the player.

Acceptance criteria:

- Given a player clicks a block 8 blocks away, when the click is processed, then the block is unchanged and the message 'Too far away' is shown to that player.

_Source: Q4_
### REQ-17 Reject mining bedrock and air (must)

The system shall reject mining clicks on air and on bedrock blocks.

Acceptance criteria:

- Given a player clicks a bedrock block within reach, when the click is processed, then the block is unchanged and the message 'You cannot mine bedrock' is shown.
- Given a player clicks an air cell within reach, when the click is processed, then no block change occurs and no item is added.

_Source: Q3, Q4_
### REQ-18 Mined block yields one item (must)

The system shall add exactly one item of the mined block's type to the player's inventory, with grass yielding dirt, leaves yielding leaves, sand yielding sand, glass yielding glass and bricks yielding bricks.

Acceptance criteria:

- Given a player mines a grass block, when the block breaks, then the player's dirt count increases by 1.
- Given a player mines a leaves block, when the block breaks, then the player's leaves count increases by 1.
- Given a player mines a stone block, when the block breaks, then the player's stone count increases by 1.
- Given a player mines a sand, glass or bricks block, when the block breaks, then the matching item count increases by 1.

_Source: Q4, developer request_
### REQ-19 Place block from hotbar (must)

The system shall place the selected hotbar item into a clicked empty cell within reach and decrease its inventory count by one.

Acceptance criteria:

- Given the player has selected dirt with count 3 and clicks an empty cell 2 blocks away, when the click is processed, then the cell becomes dirt for all players and the dirt count becomes 2.

_Source: description, Q8_
### REQ-20 Reject invalid block placement (must)

The system shall reject a placement into an occupied cell, out of reach, with a zero item count, or into a cell that overlaps the body of any player.

Acceptance criteria:

- Given the player clicks a cell that already contains a block, when the click is processed, then the world is unchanged and the message 'That space is occupied' is shown.
- Given the player clicks a cell 9 blocks away, when the click is processed, then the world is unchanged and the message 'Too far away' is shown.
- Given the selected hotbar item has count 0, when the player clicks an empty cell, then the world is unchanged and the message 'You have none of that item left' is shown.
- Given the target cell overlaps the body of the local player or of another connected player, when the player clicks that cell with a placeable item selected, then the world is unchanged and the message 'A player is in the way' is shown.

_Source: description, Q4, developer request_
### REQ-21 Ten-slot hotbar (must)

The system shall show a 10-slot hotbar at the bottom of the screen listing placeable item types in a fixed order with their counts, selectable with keys 1-9 and 0.

Acceptance criteria:

- Given the player has 5 dirt and 2 torches, when the hotbar is rendered, then the dirt slot shows 5 and the torch slot shows 2 in their fixed positions.
- Given the hotbar is rendered, when the slots are inspected, then the fixed order is dirt, stone, wood, planks, workbench, torch, bricks, glass, sand, leaves.
- Given the player presses key 3 or key 0, when the key press is handled, then the corresponding slot becomes the active slot and is visually highlighted.
- Given the player scrolls the mouse wheel down, when the scroll is handled, then the active slot moves to the next slot in the hotbar.

_Source: Q8, developer request_
### REQ-22 Inventory and crafting overlay (must)

The system shall open an overlay on key E that lists every item type with its count and every available recipe.

Acceptance criteria:

- Given the player has 4 planks and 1 wood, when the player presses E, then the overlay lists planks 4 and wood 1 together with all recipes.
- Given the overlay is open, when the player presses E again, then the overlay closes and the world view is interactive again.

_Source: Q8_
### REQ-23 Define crafting recipes (must)

The system shall provide the recipes 1 wood to 4 planks, 4 planks to 1 workbench, 1 wood plus 1 stone to 4 torches, 1 sand to 1 glass, and 2 stone to 2 bricks.

Acceptance criteria:

- Given the crafting overlay is open, when it is rendered, then it shows the five recipes with their exact inputs and outputs.
- Given the player has 1 wood and 1 stone, when the player crafts torches, then the wood count decreases by 1, the stone count decreases by 1 and the torch count increases by 4.
- Given the player has 1 sand, when the player crafts glass, then the sand count decreases by 1 and the glass count increases by 1.
- Given the player has 2 stone, when the player crafts bricks, then the stone count decreases by 2 and the bricks count increases by 2.

_Source: Q5, developer request_
### REQ-24 Craft items from anywhere (must)

The system shall allow any recipe to be crafted from the overlay without requiring proximity to a workbench.

Acceptance criteria:

- Given the player stands 40 blocks away from every placed workbench, when the player crafts a workbench from 4 planks, then the craft succeeds and the workbench count becomes 1.

_Source: Q5_
### REQ-25 Reject crafting without materials (must)

The system shall reject a craft when the player's inventory does not contain the required ingredients.

Acceptance criteria:

- Given the player has 3 planks, when the player attempts to craft a workbench, then the inventory is unchanged and the message 'Not enough materials' is shown.

_Source: Q5_
### REQ-26 Torch radial glow (must)

The system shall brighten blocks within a radius of 5 blocks of a placed torch with a soft warm overlay.

Acceptance criteria:

- Given a torch is placed in a dark cave, when the area is rendered, then blocks within 5 blocks of the torch are visibly brighter with a warm tint and blocks beyond 5 blocks are not.

_Source: Q6_
### REQ-27 Depth darkening (must)

The system shall darken solid blocks progressively with their depth below the surface when no torch light reaches them.

Acceptance criteria:

- Given no torches are placed, when a surface block and a block 20 blocks below the surface are rendered, then the deeper block is drawn visibly darker than the surface block.

_Source: Q6, developer request_
### REQ-28 See other players move (must)

The system shall show every other connected player in the world as an animated character whose movement is visible in real time.

Acceptance criteria:

- Given two players are connected, when one player walks 5 blocks, then the other player sees the movement within 200 ms.
- Given another player is standing still, when the local player looks at them, then the remote character is drawn with an idle animation.

_Source: description, Q2_
### REQ-29 Broadcast block changes (must)

The system shall broadcast every accepted block change to all players connected to the world.

Acceptance criteria:

- Given two players are connected, when one player mines a block, then the other player sees the block disappear within 200 ms.
- Given two players are connected, when one player places a block, then the other player sees the new block within 200 ms.

_Source: Q2_
### REQ-30 Persist inventory and position (must)

The system shall save each player's inventory and last position keyed by world and display name.

Acceptance criteria:

- Given a player mines blocks and crafts items, when the server is restarted and the player rejoins with the same name, then the inventory counts and last position are restored.

_Source: Q1, Q9_
### REQ-31 Fallback to spawn on rejoin (must)

The system shall place a rejoining player at the world spawn point when their saved position is inside a solid block.

Acceptance criteria:

- Given a player's saved position is now inside a solid block, when the player rejoins, then they appear standing on the surface at the middle of the world.
- Given a player joins for the first time, when they enter the world, then they appear standing on the surface at the middle of the world.

_Source: Q9_
### REQ-32 Handle player disconnect (must)

The system shall remove a disconnected player from the world, free their display name and save their position.

Acceptance criteria:

- Given a player closes the browser, when the server detects the closed connection, then the other players no longer see that character.
- Given a player disconnects, when they rejoin with the same name, then the join succeeds and their saved position is restored.

_Source: Q1, Q9_
### REQ-33 Show feedback for rejected actions (must)

The system shall display a text message naming the reason whenever a player action is rejected.

Acceptance criteria:

- Given a player action is rejected, when the rejection is received, then a message describing the reason is displayed on screen for at least 2 seconds.
- Given a rejection message is displayed, when the player performs a valid action, then the message is replaced by the new feedback.

_Source: description_
### REQ-40 Solid and non-solid block types (must)

The system shall treat grass, dirt, sand, stone, wood, planks, glass, bricks and bedrock as solid blocks that block player movement, and torches, leaves and workbenches as non-solid blocks that players pass through.

Acceptance criteria:

- Given a torch, leaves or workbench block is directly to the player's right, when the player holds right, then the player moves through the block without stopping.
- Given a player falls onto a leaves block, when frames are simulated, then the player continues falling through it and does not rest on top of it.
- Given a grass, dirt, sand, stone, wood, planks, glass, bricks or bedrock block is directly to the player's right, when the player holds right, then the player stops at the block's edge and does not pass through it.
- Given a player stands on a workbench, torch or leaves block, when the player presses Space or W, then no jump is applied because the block does not support the player.

_Source: developer request_
### REQ-41 Send world state on join (must)

The system shall send the full current block grid, generated terrain with all stored changes applied, to a client when it joins, before that player can act.

Acceptance criteria:

- Given another player has already mined blocks, when a new player joins, then the joining client displays the current grid including those mined blocks.
- Given a freshly generated world with no edits, when a player joins, then the client displays terrain identical to the server's generated grid.

_Source: description, Q2, Q3, AI review_
### REQ-42 Single round sun with glow (must)

The system shall draw exactly one sun in the sky as a round yellow disc with a soft glow.

Acceptance criteria:

- Given the sky is rendered at any time of day, when the sky is inspected, then at most one sun is visible.
- Given the sun is visible, when it is rendered, then it is drawn as a round yellow disc surrounded by a soft glow.
- Given the sky is rendered, when the sun and the clouds are compared, then no cloud is drawn as a large flat white oval that could be mistaken for a sun.

_Source: developer request_
### REQ-43 Fluffy drifting clouds (must)

The system shall draw at most 6 clouds, each as a fluffy group of overlapping white circles that drifts slowly across the sky.

Acceptance criteria:

- Given the sky is rendered, when the clouds are counted, then at most 6 clouds are visible.
- Given a cloud is rendered, when it is inspected, then it is drawn as a fluffy group of overlapping white circles.
- Given the game runs for 10 seconds, when the cloud positions at the start and end are compared, then every cloud has drifted slowly and horizontally.

_Source: developer request_
### REQ-44 Four-minute day/night cycle (must)

The system shall run a repeating 240-second day/night cycle consisting of 150 seconds day, 30 seconds sunset, 60 seconds night and 30 seconds sunrise.

Acceptance criteria:

- Given a cycle starts in the day phase, when 150 seconds of shared time elapse, then the phase changes from day to sunset.
- Given the sunset phase starts, when 30 seconds elapse, then the phase changes to night.
- Given the night phase starts, when 60 seconds elapse, then the phase changes to sunrise.
- Given the sunrise phase starts, when 30 seconds elapse, then the phase changes back to day and a new 240-second cycle begins.

_Source: developer request_
### REQ-45 Sun and moon arc with stars (must)

The system shall move the sun across the sky in an arc during the day, set it at sunset, and at night move a moon along the same arc while stars are visible.

Acceptance criteria:

- Given the phase is day, when frames are rendered across the day, then the sun moves along an arc from one horizon to the other and disappears below the horizon at sunset.
- Given the phase is night, when frames are rendered, then a moon moves along the same arc and stars are visible in the sky.
- Given the phase is sunset or sunrise, when the sky is rendered, then the sun is drawn near the horizon.

_Source: developer request_
### REQ-46 Smooth sky colour blending (must)

The system shall blend the sky colour smoothly between blue by day, orange/pink at sunset and sunrise, and dark navy at night.

Acceptance criteria:

- Given the phase is day, when the sky is rendered, then the sky colour is blue.
- Given the phase is sunset or sunrise, when the sky is rendered, then the sky colour is orange/pink.
- Given the phase is night, when the sky is rendered, then the sky colour is dark navy.
- Given the phase changes, when frames are rendered across the transition, then the sky colour blends smoothly with no sudden jump.

_Source: developer request_
### REQ-47 Night darkening of the surface (must)

The system shall darken solid blocks and players on and above the surface at night by at most 65% while keeping them visible, leave depth-based underground darkening unchanged, and let torch light brighten the surface at night.

Acceptance criteria:

- Given the phase is night and no torch is nearby, when a surface block and a player standing on the surface are rendered, then both are drawn darker than during the day but remain visible, and no more than 65% darker.
- Given the phase is night and a torch is placed on the surface, when blocks within 5 blocks of the torch are rendered, then they are visibly brightened by the torch light exactly as underground.
- Given the phase is night, when a block 20 blocks below the surface is rendered, then its depth-based darkening is the same as during the day.

_Source: developer request_
### REQ-48 Shared time of day for all players (must)

The system shall derive the time of day from a shared clock carried in world_state so that all connected players see the same phase and sun or moon position.

Acceptance criteria:

- Given two players are connected, when both render the sky at the same moment, then both show the same phase and the same sun or moon position within 1 second.
- Given a player joins while the shared clock is in the night phase, when they enter the world, then they see night rather than day.
- Given the server sends a world_state message, when a client receives it, then the message contains the current position within the day/night cycle.

_Source: developer request_
### REQ-49 Sun or moon phase indicator (should)

The system shall show a small indicator in a top corner of the screen with a sun or moon symbol for the current part of the day.

Acceptance criteria:

- Given the phase is day or sunset, when the HUD is rendered, then a sun symbol is shown in a top corner of the screen.
- Given the phase is night or sunrise, when the HUD is rendered, then a moon symbol is shown in a top corner of the screen.
- Given the phase changes, when the HUD is rendered after the change, then the indicator shows the symbol for the new phase.

_Source: developer request_
### REQ-50 Generate sand patches (must)

The system shall generate 2 to 3 sand patches on the surface, each 6 to 10 columns wide, replacing grass and the top 3 dirt blocks in those columns, with no trees on sand.

Acceptance criteria:

- Given a freshly generated world, when the surface is inspected, then it contains 2 to 3 sand patches and each patch is 6 to 10 columns wide.
- Given a sand patch column, when the column is inspected, then the surface block is sand and the next 3 blocks below are sand instead of dirt.
- Given a sand patch column, when the column is inspected, then no tree trunk or leaves occupy that column.

_Source: developer request_
### REQ-51 See-through glass rendering (must)

The system shall draw glass as a light blue see-through block with a white frame so that the sky or background shows through it.

Acceptance criteria:

- Given a glass block is rendered with sky behind it, when the block is drawn, then the sky or background is visible through the glass.
- Given a glass block is rendered, when it is inspected, then it is drawn light blue with a white frame.

_Source: developer request_
### REQ-52 Picture-based item tiles (must)

The system shall render hotbar slots and inventory overlay items as small pictures of the real block texture, with the count as a badge in the bottom-right corner and the item name as a tooltip, and shall draw slots with count 0 faded.

Acceptance criteria:

- Given the hotbar or inventory overlay is rendered, when an item tile is inspected, then it shows the same block texture drawing used in the world rather than a flat colour square.
- Given an item tile has a count, when it is rendered, then the count is shown as a badge in the bottom-right corner and the item name is available as a tooltip.
- Given an item tile has count 0, when it is rendered, then the picture is faded.

_Source: developer request_
### REQ-53 Recipe pictures and disabled Craft button (must)

The system shall show each recipe in the inventory overlay as pictures of its input and output items with a Craft button that is disabled when the player does not have the ingredients.

Acceptance criteria:

- Given the inventory overlay is open, when a recipe is rendered, then it shows the input and output items as pictures with their counts, for example 2 x [stone] -> 2 x [bricks].
- Given the player lacks the ingredients for a recipe, when the recipe is rendered, then its Craft button is disabled.
- Given the player has the ingredients for a recipe, when the recipe is rendered, then its Craft button is enabled.

_Source: developer request_
### REQ-54 No overlay on air above ground (must)

The system shall not draw any per-cell darkening overlay on air cells above the ground surface, where the ground surface is the first solid terrain block (grass, dirt, sand or stone) from the top ignoring trees, while air below that surface remains depth-darkened and torch-lit.

Acceptance criteria:

- Given an air cell above the ground surface around a tree or in a dug area, when the world is rendered in any phase, then no light or dark per-cell overlay is drawn on that air cell.
- Given the phase is night, when air or sky cells above the ground surface are rendered, then the moon and stars are not dimmed by the night darkening.
- Given an air cell below the ground surface in a tunnel or cave, when it is rendered without a nearby torch, then it is darkened by depth and is brightened by a torch within 5 blocks.

_Source: developer request_

## Non-functional requirements

### REQ-34 Server-authoritative game state (must)

The system shall treat the server as the sole authority for block state, inventory contents and crafting results.

Acceptance criteria:

- Given a client sends a craft request without the required ingredients, when the server processes it, then the inventory is unchanged and an error is returned to that client.
- Given a client sends a block change for a bedrock block, when the server processes it, then the change is rejected and the block stays bedrock for all players.

_Source: Q2_
### REQ-35 Smooth 60 fps rendering (must)

The system shall render the game at an average of at least 55 frames per second over 10 seconds of continuous movement with two players connected on a laptop with integrated graphics at 1920x1080.

Acceptance criteria:

- Given the world is loaded with two players connected on a laptop with integrated graphics at 1920x1080, when the frame rate is measured over 10 seconds of continuous movement, then the average frame rate is at least 55 fps.

_Source: description, AI review_
### REQ-36 Configure seed by environment variable (should)

The system shall read the world seed from an environment variable and fall back to a default seed when it is unset.

Acceptance criteria:

- Given BLOCKWORLD_SEED is set to 42, when the server starts, then the world is generated from seed 42.
- Given BLOCKWORLD_SEED is unset, when the server starts, then the default seed is used and the chosen seed is written to the server log.

_Source: Q7_
### REQ-37 Recipes defined as data (should)

The system shall define crafting recipes as structured data separate from the crafting logic.

Acceptance criteria:

- Given a new recipe is added to the recipe data, when the server restarts, then the recipe appears in the crafting overlay and can be crafted without changing crafting code.

_Source: Q5_
### REQ-38 Durable world storage (must)

The system shall commit each accepted block change to SQLite before acknowledging it to the client.

Acceptance criteria:

- Given a player mines a block, when the server process is killed immediately afterwards, then after restart the mined block is still air.

_Source: Q3, description_
### REQ-39 Store only changed blocks (should)

The system shall store only blocks that differ from the generated terrain in the database.

Acceptance criteria:

- Given a freshly generated world with no player edits, when the block table is counted, then it contains zero rows.
- Given a player mines one block, when the block table is counted, then it contains exactly one row for that position.

_Source: Q3_

## Assumptions

- Display names are 1-16 characters after trimming and uniqueness is compared case-insensitively.
- The maximum speed used for position validation is 12 blocks per second horizontally and 30 blocks per second vertically.
- Reach of 5 blocks is measured as the Euclidean distance between the player's centre and the block's centre, in block units.
- The hotbar's fixed order is dirt, stone, wood, planks, workbench, torch, bricks, glass, sand, leaves, selectable with keys 1-9 and 0.
- Item types are dirt, stone, wood, planks, workbench, torch, bricks, glass, sand and leaves.
- The camera follows the player and shows roughly 40x22 blocks at a time.
- Torch light is purely visual and does not affect mining, placement or any game rule.
- Crafting is instant with no crafting time or queue.
- The server is written in Python, uses one WebSocket connection per player and stores data in SQLite.
- There is exactly one shared world per server instance; no world selection or creation exists.
- The start screen shows only a name field and a Play button.
- For placement overlap checks, a player's body occupies exactly the single block cell containing that player's centre position.
- Non-solid blocks still occupy their cell for mining and placement purposes: they can be mined and their cell counts as occupied when placing a block.
- The shared time of day is carried in a single field of the world_state message (the current position within the 240-second cycle) so that all clients agree; clients interpolate between updates.
- Sunset and sunrise are transitional phases: the sun/moon indicator shows the sun during day and sunset and the moon during night and sunrise.
- Night darkening multiplies the brightness of surface blocks and players by a factor of at least 0.35, i.e. at most 65% darker, and never makes them invisible.
- Clouds drift at a slow constant horizontal speed and wrap around the sky; stars are small static points that fade in at night.
- Sand patches are 2-3 patches of 6-10 columns, replacing grass and the top 3 dirt blocks, with no trees on sand.
- Glass is drawn light blue and see-through with a white frame; bricks are drawn red/brown with mortar lines.
- The ground surface for darkening is the first solid terrain block (grass, dirt, sand or stone) from the top, ignoring trees; air above it gets no per-cell overlay.
- Leaves are non-solid but collectable and placeable.

## Out of scope

- User accounts, passwords and authentication.
- Multiple named worlds or player-created worlds.
- Infinite or horizontally scrolling world generation.
- Mobs, combat, health, hunger and damage.
- Dynamic weather such as rain, snow or storms.
- Sound and music.
- Touch and mobile controls.
- In-game text chat between players.
- Per-block mining time and block hardness.
- Item stacking limits and a slot-based inventory grid.
- Water, lava and fluid simulation.
- Redstone-like mechanisms and electricity.
- Administrator tools, moderation and ban lists.
- Anti-cheat beyond server-side position validation.
- World export, import or sharing of saves.
- Moon phases, eclipses and astronomically accurate sun/moon paths.
- Player-controlled time of day or a time-skip command.
