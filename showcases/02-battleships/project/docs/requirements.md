# Requirements: Showcase Medium - Battleships

Battleships is a browser-based, hot-seat naval strategy game for two human players sharing one device. Each player enters a display name, places a fleet of five ships on an 8x8 board, and then the players alternate attacks behind a handover screen until one fleet is sunk. A Python REST backend with a SQLite database persists the full game state so a game survives page refreshes and backend restarts, while a player token ensures a player only ever sees their own unhit ship positions. The backend also keeps persistent lifetime win totals per player name, shown on a statistics screen.

## User roles

- **Player**: One of the two human participants in a game. Enters a display name, places their own fleet, attacks the opponent's board on their turn, and can resume the game after a refresh using the game id in the URL and their stored player token. A player's lifetime win total is tracked under their display name.

## Functional requirements

### REQ-1 Create a new game (must)

The system shall create a new game session with two player display names entered on the start screen.

Acceptance criteria:

- Given the start screen, when the visitor enters the names "Alice" and "Bob" and submits, then a game session is created with status "placing" and the browser is navigated to a URL containing the new game id.
- Given the start screen, when one name field is empty or contains only whitespace and the visitor submits, then no game is created and the message "Both player names are required" is shown.
- Given the start screen, when a name longer than 20 characters is entered, then the message "Names must be 20 characters or fewer" is shown and no game is created.

_Source: description, Q2, Q9_
### REQ-2 Manual ship placement (must)

The system shall let a player place each of the five ships (lengths 2, 3, 3, 4, 5) on their own 8x8 board by clicking a cell with a horizontal or vertical orientation selected.

Acceptance criteria:

- Given an empty board with orientation horizontal and a ship of length 3 selected, when the player clicks cell B3, then the ship occupies B3, B4 and B5 and is rendered on those cells.
- Given an empty board with orientation vertical and a ship of length 3 selected, when the player clicks cell B3, then the ship occupies B3, C3 and D3 and is rendered on those cells.
- Given a placed ship, when the player selects it and clicks a different valid cell, then the ship is moved to the new position and the old cells are cleared.

_Source: Q6_
### REQ-3 Automatic ship placement (should)

The system shall provide an automatic-placement action that places all five ships on the player's board in valid positions.

Acceptance criteria:

- Given an empty board, when the player clicks "Auto-place", then exactly five ships of lengths 2, 3, 3, 4 and 5 are placed, all within the board and none overlapping.
- Given a board with some ships already placed, when the player clicks "Auto-place", then the existing placements are discarded and replaced by a complete valid fleet.

_Source: Q6_
### REQ-4 Reject invalid ship placement (must)

The system shall reject a ship placement that extends outside the board or overlaps another ship, leaving the board unchanged.

Acceptance criteria:

- Given an 8x8 board and a ship of length 5 with horizontal orientation, when the player clicks cell E6, then the placement is rejected with the message "Ship does not fit on the board" and no ship is placed.
- Given a ship already occupying C3, C4 and C5, when the player attempts to place another ship on C4, then the placement is rejected with the message "Ships cannot overlap" and the board is unchanged.

_Source: Q6_
### REQ-5 Confirm completed fleet (must)

The system shall let a player confirm their fleet only after all five ships have been placed.

Acceptance criteria:

- Given a player has placed all five ships, when they click "Ready", then their board is locked and the game advances to the next placement or battle phase.
- Given a player has placed four ships, when they view the board, then the "Ready" button is disabled and the message "Place all 5 ships before confirming" is shown.
- Given a player has confirmed their fleet, when they attempt to move a ship, then the change is rejected with the message "Your fleet is locked".

_Source: Q6, Q5_
### REQ-6 Handover screen between turns (must)

The system shall display a handover screen that hides both boards whenever the active player changes, until the incoming player confirms their identity.

Acceptance criteria:

- Given it is Alice's turn and she completes a valid attack, when the turn passes to Bob, then a handover screen is shown that displays no ship or attack information and contains the button "I am Bob".
- Given the handover screen for Bob is shown, when Bob clicks "I am Bob", then the battle view is shown with Bob's own board visible and Alice's unhit ships hidden.
- Given the handover screen is shown, when the page is refreshed, then the handover screen is shown again rather than the battle view.

_Source: Q1, Q7_
### REQ-7 Attack a cell (must)

The system shall resolve an attack on an unattacked opponent cell as HIT when a ship occupies that cell and MISS otherwise.

Acceptance criteria:

- Given it is Alice's turn and Bob's cell C4 holds a ship, when Alice attacks C4, then the response result is "HIT" and C4 is marked as a hit on both players' views of Bob's board.
- Given it is Alice's turn and Bob's cell C4 holds no ship, when Alice attacks C4, then the response result is "MISS" and C4 is marked as a miss.
- Given Alice attacks C4, when the attack is recorded, then the attack is stored with the game id, the attacking player, the coordinates and the result.

_Source: Q5, Q3_
### REQ-8 Reject invalid attack (must)

The system shall reject an attack on an already attacked cell or a cell outside the board without consuming the turn.

Acceptance criteria:

- Given Alice already attacked C4, when she attacks C4 again, then the request is rejected with the message "Cell already attacked" and the current player remains Alice.
- Given Alice attacks cell J9 on an 8x8 board, then the request is rejected with the message "Cell is outside the board" and the current player remains Alice.
- Given it is Bob's turn, when Alice submits an attack using her player token, then the request is rejected with the message "It is not your turn" and no attack is recorded.

_Source: Q5, Q7_
### REQ-9 Turn passes after valid attack (must)

The system shall pass the turn to the other player after every valid attack that does not finish the game, regardless of whether the result was HIT or MISS.

Acceptance criteria:

- Given it is Alice's turn, when her attack resolves as a HIT and the game is not finished, then the current player becomes Bob.
- Given it is Alice's turn, when her attack resolves as a MISS, then the current player becomes Bob.
- Given Alice's attack finishes the game, when it resolves, then the current player remains Alice.

_Source: Q5, REQ-29, AI review_
### REQ-10 Detect and report sunk ships (must)

The system shall mark a ship as sunk when all of its cells have been hit and shall report it in the game state, while the attack result stays HIT.

Acceptance criteria:

- Given Bob's length-3 ship has two of three cells hit, when Alice hits the third cell, then the attack result is "HIT" and the ship is listed as sunk in the public game state.
- Given Bob's length-3 ship has two of three cells hit, when Alice hits a cell of a different ship, then the length-3 ship is not listed as sunk.

_Source: Q5, AI review_
### REQ-11 End game and announce winner (must)

The system shall end the game when all ship cells of one player have been hit and shall announce the other player as the winner.

Acceptance criteria:

- Given all 17 ship cells of Bob's fleet have been hit, when the final hit resolves, then the game status becomes "finished" and the winner is announced as Alice.
- Given a finished game, when either player submits an attack, then the request is rejected with the message "Game is over" and no attack is recorded.
- Given a finished game, when the public game state is requested, then it contains the status "finished" and the winner's name.

_Source: Q5, Q3_
### REQ-12 Start a new game after finishing (should)

The system shall let players start a new game session from a finished game without deleting the finished game.

Acceptance criteria:

- Given a finished game, when a player clicks "New game", then a new game session with a new game id is created and the browser navigates to it.
- Given a finished game G1, when a new game G2 is created, then requesting G1 by its id still returns its finished state and winner.

_Source: Q5, Q9_
### REQ-13 Hide unhit ships in public state (must)

The system shall never include the coordinates of unhit ships of either player in the public game-state response.

Acceptance criteria:

- Given a game in progress, when any client requests the public game state, then the response contains no coordinate of any unhit ship of either player.
- Given a game in progress, when the public game state is requested, then it contains both player names, the current player, the status, the winner if finished, and all attacks with their results.
- Given a ship has been sunk, when the public game state is requested, then the sunk ship's coordinates are included.

_Source: Q4, Q7_
### REQ-14 Own fleet requires player token (must)

The system shall return a player's own ship positions only for a request carrying that player's token for that game.

Acceptance criteria:

- Given Alice's player token, when Alice requests her own board, then the response contains the positions of her five ships.
- Given Bob's player token, when a request is made for Alice's board, then the request is rejected with HTTP 403 and the message "Invalid player token for this game".
- Given a request for a player's own board with a missing or unknown token, then the request is rejected with HTTP 403 and no ship positions are returned.

_Source: Q7_
### REQ-15 Persist game state across restarts (must)

The system shall persist the complete game state in SQLite so that a game survives a browser refresh and a backend restart.

Acceptance criteria:

- Given a game in progress with placed fleets and recorded attacks, when the backend process is restarted, then requesting the game returns the same boards, attacks, current player and status.
- Given a game in progress, when the browser is refreshed, then the game is displayed in the same state as before the refresh.

_Source: Q3, Q8_
### REQ-16 Resume a game from URL and token (must)

The system shall resume a game from the game id in the URL combined with the player token stored in the browser, showing the handover screen when a handover is pending.

Acceptance criteria:

- Given a player has a stored token for game G1 and no handover is pending, when they open the URL containing G1's id, then the game resumes at the correct screen with their own board visible.
- Given a handover screen is pending for the player, when they refresh or reopen the URL, then the handover screen is shown again and no board is visible.
- Given a browser with no stored token for game G1, when the URL containing G1's id is opened, then the game is shown in spectator-safe public view with no player's ships visible.
- Given a URL containing an unknown game id, when it is opened, then the message "Game not found" is shown.

_Source: Q8, Q7, developer edit, AI review_
### REQ-17 Isolate concurrent games (must)

The system shall keep the state of concurrently existing games independent of each other.

Acceptance criteria:

- Given games G1 and G2 exist, when a valid attack is made in G1, then the state of G2 is unchanged.
- Given games G1 and G2 exist, when a player token for G1 is used against G2, then the request is rejected with HTTP 403.

_Source: Q9_
### REQ-18 Show attack history (should)

The system shall display the ordered history of attacks for the current game to both players.

Acceptance criteria:

- Given a game with three recorded attacks, when the battle view is shown, then all three attacks are listed in order with attacker name, coordinates and result.
- Given a new attack resolves, when the view updates, then the new attack appears at the end of the history without a page reload.

_Source: Q3, Q4_
### REQ-26 Handover before second placement (must)

The system shall show a handover screen hiding both boards between the first and second player's placement phases, until the second player confirms their identity.

Acceptance criteria:

- Given Alice has confirmed her fleet, when Bob's placement phase begins, then a handover screen is shown that displays no ship information and contains the button "I am Bob".
- Given the placement handover screen for Bob is shown, when Bob clicks "I am Bob", then Bob's empty board is shown with Alice's ships hidden.

_Source: Q1, Q6, AI review_
### REQ-27 First attacker is first player (must)

The system shall make the first player (the first name entered at game creation) the active player for the first attack once both fleets are confirmed.

Acceptance criteria:

- Given Alice was entered first and both players have confirmed their fleets, when the battle phase begins, then the current player is Alice.
- Given Bob was entered first and both players have confirmed their fleets, when the battle phase begins, then the current player is Bob.

_Source: assumptions, Q5, AI review_
### REQ-28 Store both player tokens (must)

The system shall store both players' tokens in the browser keyed by game id and shall send only the token of the player currently confirmed at the screen.

Acceptance criteria:

- Given a newly created game, when the start screen completes, then both player tokens are stored in the browser under that game id.
- Given both tokens are stored and Bob has confirmed the handover screen, when Bob requests his own board, then only Bob's token is sent.
- Given both tokens are stored and the handover screen is showing, when any own-board request is made, then no player's token is sent until a player confirms.

_Source: Q7, Q8, assumptions, AI review_
### REQ-29 No handover after winning attack (must)

The system shall not pass the turn or show a handover screen after an attack that finishes the game, and shall instead show the winner announcement to both players.

Acceptance criteria:

- Given Alice's attack sinks Bob's last ship, when the attack resolves, then the game status becomes "finished" and the winner announcement is shown to both players without a handover screen.
- Given a finished game, when the public game state is requested, then the current player is unchanged from the attacker and no handover is pending.

_Source: REQ-9, REQ-11, AI review_
### REQ-30 Record exactly one win per game (must)

The system shall credit exactly one lifetime win to the winner of a game when that game reaches status "finished", no matter how often the game state or result is subsequently requested.

Acceptance criteria:

- Given Alice wins game G1, when the final hit resolves, then Alice's lifetime win total increases by exactly one.
- Given Alice has won game G1, when the public game state for G1 is requested five times and the page is refreshed twice, then Alice's lifetime win total is still increased by exactly one.
- Given a game that is not finished, when its game state is requested, then no player's lifetime win total changes.

_Source: developer request_
### REQ-31 Persist lifetime win statistics (must)

The system shall persist lifetime win totals per player name in SQLite so that they survive a backend restart and are not reset when a new game is started.

Acceptance criteria:

- Given Alice has 3 lifetime wins, when the backend process is restarted, then the statistics still report Alice with 3 wins.
- Given Alice has 3 lifetime wins, when a new game is created and played, then Alice's total is not reset and increases only if she wins that new game.
- Given a finished game G1 won by Alice, when a new game G2 is created, then G1's win remains counted in Alice's total.

_Source: developer request_
### REQ-32 Statistics screen (must)

The system shall provide a statistics screen that lists every player name with a recorded win and that player's total number of wins.

Acceptance criteria:

- Given Alice has 3 wins and Bob has 1 win, when the statistics screen is opened, then both names are listed with their totals of 3 and 1.
- Given no game has been completed yet, when the statistics screen is opened, then it shows the message "No games completed yet" and no player rows.
- Given the statistics screen is open, when a game finishes and the screen is refreshed, then the winner's updated total is shown.
- Given a visitor with no player token, when the statistics data is requested, then the totals are returned without requiring a token.

_Source: developer request_

## Non-functional requirements

### REQ-19 API response time (should)

The system shall respond to game-state and attack API requests within 300 milliseconds at the 95th percentile with 100 games stored in the database.

Acceptance criteria:

- Given 100 games in the database, when 200 game-state requests are issued, then at least 95 percent complete within 300 milliseconds.
- Given a game in progress, when an attack request is issued, then the response is returned within 300 milliseconds.

_Source: description, Q4_
### REQ-20 Unguessable player tokens (must)

The system shall generate player tokens with at least 128 bits of randomness that cannot be derived from the game id or player name.

Acceptance criteria:

- Given a newly created game, when the two player tokens are inspected, then each is at least 32 characters long and is not a sequential or predictable value.
- Given 1000 generated tokens, when they are compared, then no two tokens are identical.

_Source: Q7_
### REQ-21 Desktop-first responsive layout (should)

The system shall render both 8x8 boards fully without horizontal scrolling at viewport widths of 1024 pixels and above.

Acceptance criteria:

- Given a viewport of 1280x800, when the battle view is shown, then both boards and the attack history are visible without horizontal scrolling.
- Given a viewport of 1024x768, when the placement view is shown, then the board and the orientation control are fully visible without horizontal scrolling.

_Source: Q10_
### REQ-22 Separate rules from persistence (should)

The system shall implement the game rules in a module that has no dependency on the database layer.

Acceptance criteria:

- Given the game-rules module, when its imports are inspected, then it imports no database or HTTP framework modules.
- Given the game-rules module, when its unit tests are run, then they pass without a database connection being configured.

_Source: Q3, description_
### REQ-23 Single-command deployment (should)

The system shall start the backend, serve the frontend and create the SQLite schema with a single documented command.

Acceptance criteria:

- Given a clean checkout with dependencies installed, when the documented start command is run, then the frontend and REST API are reachable on one port.
- Given no database file exists, when the application starts, then the SQLite schema is created automatically and a game can be created.

_Source: description_
### REQ-24 Prevent duplicate attacks in storage (must)

The system shall enforce at the database level that a given cell on a given player's board can be attacked at most once per game.

Acceptance criteria:

- Given an attack on cell C4 on Bob's board in game G1 is stored, when a second attack row for C4 on Bob's board in G1 is inserted directly, then the insert fails with a uniqueness constraint violation.
- Given Alice attacked C4 on Bob's board in game G1, when Bob attacks C4 on Alice's board in G1, then the insert succeeds.
- Given the same cell C4 on Bob's board is attacked in game G2, when the attack is stored, then the insert succeeds.

_Source: Q3, Q5, AI review_
### REQ-25 Consistent JSON error responses (must)

The system shall return every API error as a JSON object containing a human-readable message and an appropriate HTTP status code, without exposing stack traces.

Acceptance criteria:

- Given an invalid attack request, when the API responds, then the body is a JSON object with a "message" field and the status code is 400 or 403.
- Given an unexpected server error, when the API responds, then the status code is 500, the body contains a generic message, and no stack trace or file path is included.

_Source: Q4, Q7_
### REQ-33 Enforce one win record per game (must)

The system shall enforce at the database level that at most one win record exists per finished game.

Acceptance criteria:

- Given a win record for game G1 is stored, when a second win record for G1 is inserted directly, then the insert fails with a uniqueness constraint violation.
- Given Alice wins game G1 and Bob wins game G2, when both wins are stored, then two win records exist and the totals are Alice 1 and Bob 1.

_Source: developer request_

## Assumptions

- Display names are 1-20 characters after trimming; duplicate names are allowed and players are distinguished by their tokens.
- The game id is a random, URL-safe string; the player token is stored in browser localStorage keyed by game id.
- A game has two phases, "placing" and "battle", plus the terminal status "finished"; both players place their fleets before the first attack.
- The first player to attack is the player who created the game (the first name entered).
- The handover screen is a client-side view; the server still enforces turn ownership so a hidden board cannot be bypassed by calling the API directly.
- The public game state is readable without a token so that a shared browser can render the handover screen and the finished-game summary.
- No undo, no re-placement after confirmation, and no timeouts or turn clocks.
- The frontend polls or re-fetches the game state after each action; no WebSocket or server push is implemented.
- Lifetime statistics are keyed by the trimmed display name, so two different people using the same name share one win total; only wins are tracked, not losses or games played.
- Statistics are public read-only data and are readable without a player token.

## Out of scope

- User accounts, login and authentication
- Online multiplayer over the network, matchmaking and lobbies
- In-game chat
- AI or computer opponent
- Leaderboards, rankings and player profiles beyond the simple name-and-wins list
- Mobile-specific optimisation and native mobile apps
- Undo, replay or move history export
- Spectator mode beyond the token-less public view
- Sound effects and animations beyond basic UI feedback
