# Requirements: showcase-tictactoe-final

A browser-based Tic-Tac-Toe game for two players sharing one device. A Python backend renders the 3×3 board as HTML, keeps the authoritative game state in a cookie-based server session, and validates every move. The product is deliberately minimal: alternating X/O turns, win and draw detection, a locked board after the game ends, a visible move counter, and a restart button — with no accounts, database, AI, or network multiplayer.

## User roles

- **Player**: A person playing Tic-Tac-Toe in a browser. Two players share one device and one browser session, taking turns as X and O.

## Functional requirements

### REQ-1 Render 3×3 board (must)

The system shall render a 3×3 grid of nine empty cells when a player opens the application with no game in progress.

Acceptance criteria:

- Given a browser with no session cookie, when the player requests the application root, then the response is HTTP 200 and contains exactly nine empty cell elements arranged in three rows of three.
- Given a new game, when the page is rendered, then no cell contains an X or an O.

_Source: description, Q1_
### REQ-2 X moves first (must)

The system shall assign the first move of every new game to player X.

Acceptance criteria:

- Given a newly created game, when the player submits the first move, then the mark placed on the board is X.
- Given a newly created game, when the page is rendered, then the status line reads "X's turn".

_Source: description, Q3_
### REQ-3 Place mark on empty cell (must)

The system shall place the current player's mark in the selected cell when the player submits a move for an empty cell.

Acceptance criteria:

- Given an empty board and X's turn, when the player submits a move for row 1 column 1, then the re-rendered board shows X in row 1 column 1.
- Given X in row 1 column 1 and O's turn, when the player submits a move for row 2 column 2, then the re-rendered board shows O in row 2 column 2 and X still in row 1 column 1.

_Source: description_
### REQ-4 Alternate turns (must)

The system shall alternate the active player between X and O after each accepted move.

Acceptance criteria:

- Given X has just made an accepted move, when the board is re-rendered, then the status line reads "O's turn".
- Given O has just made an accepted move, when the board is re-rendered, then the status line reads "X's turn".

_Source: description_
### REQ-5 Reject occupied cell (must)

The system shall reject a move targeting a cell that already contains a mark, leaving the board and the active player unchanged.

Acceptance criteria:

- Given row 1 column 1 contains X and it is O's turn, when the player submits a move for row 1 column 1, then the board is re-rendered unchanged and the status line still reads "O's turn".
- Given row 1 column 1 contains X and it is O's turn, when the player submits a move for row 1 column 1, then the page shows the inline error message "That cell is already taken."

_Source: description, Q7_
### REQ-6 Detect horizontal win (must)

The system shall detect a win when one player occupies all three cells of any row.

Acceptance criteria:

- Given X occupies row 1 columns 1 and 2 and it is X's turn, when X plays row 1 column 3, then the status line reads "X wins".
- Given O occupies row 3 columns 1, 2 and 3, when the board is re-rendered, then the status line reads "O wins".

_Source: description_
### REQ-7 Detect vertical win (must)

The system shall detect a win when one player occupies all three cells of any column.

Acceptance criteria:

- Given X occupies column 2 rows 1 and 2 and it is X's turn, when X plays column 2 row 3, then the status line reads "X wins".
- Given O occupies column 1 rows 1, 2 and 3, when the board is re-rendered, then the status line reads "O wins".

_Source: description_
### REQ-8 Detect diagonal win (must)

The system shall detect a win when one player occupies all three cells of either diagonal.

Acceptance criteria:

- Given X occupies row 1 column 1 and row 2 column 2 and it is X's turn, when X plays row 3 column 3, then the status line reads "X wins".
- Given O occupies row 1 column 3 and row 2 column 2 and it is O's turn, when O plays row 3 column 1, then the status line reads "O wins".

_Source: description_
### REQ-9 Detect draw (must)

The system shall detect a draw when all nine cells are filled and neither player has three in a line.

Acceptance criteria:

- Given eight cells are filled with no winning line and one cell is empty, when the final mark is placed without forming a line, then the status line reads "Draw".
- Given a drawn game, when the board is re-rendered, then no cell is empty and no winner is reported.

_Source: description_
### REQ-10 Lock board after game end (must)

The system shall lock the board once a win or a draw has been detected so that no further marks can be placed.

Acceptance criteria:

- Given X has won, when the player submits a move for any empty cell, then the board is re-rendered unchanged and the status line still reads "X wins".
- Given a drawn game, when the player submits a move for any cell, then the board is re-rendered unchanged and the status line still reads "Draw".

_Source: Q8_
### REQ-11 Report move after game end (must)

The system shall show an inline error message when a move is submitted after the game has ended.

Acceptance criteria:

- Given the game has ended, when the player submits a move, then the page shows the inline error message "The game is over. Press Restart to play again."
- Given the game has ended, when the player submits a move, then the active player and the board contents are unchanged.

_Source: Q7, Q8_
### REQ-12 Restart game (must)

The system shall clear the board and start a new game with X to move when the player activates the restart control.

Acceptance criteria:

- Given a game in progress with several marks on the board, when the player activates Restart, then all nine cells are empty and the status line reads "X's turn".
- Given a finished game showing "X wins", when the player activates Restart, then all nine cells are empty, the status line reads "X's turn", and no error message is shown.

_Source: description, Q3_
### REQ-13 Show current player (must)

The system shall display whose turn it is while a game is in progress.

Acceptance criteria:

- Given a new game, when the page is rendered, then the status line reads "X's turn".
- Given X has just moved, when the page is rendered, then the status line reads "O's turn".

_Source: description_
### REQ-14 Show game result (must)

The system shall display the game result as "X wins", "O wins", or "Draw" once the game has ended.

Acceptance criteria:

- Given X completes a winning line, when the page is rendered, then the status line reads "X wins".
- Given the board fills with no winning line, when the page is rendered, then the status line reads "Draw".

_Source: description_
### REQ-15 Independent games per session (must)

The system shall keep each browser session's game state independent of every other browser session, and tabs sharing one cookie are treated as the same session and therefore the same game.

Acceptance criteria:

- Given two browser sessions A and B, when session A places X in row 1 column 1, then session B's board still shows row 1 column 1 as empty.
- Given session A has finished a game, when session B loads the application, then session B sees a fresh board with "X's turn".
- Given two tabs in the same browser sharing one session cookie, when a move is made in one tab, then a reload of the other tab shows that same move.

_Source: Q2, Q4, AI review_
### REQ-16 Server-authoritative state (must)

The system shall derive the placed mark and the active player from server-side session state rather than from client-submitted values.

Acceptance criteria:

- Given it is X's turn, when a request is submitted that includes an extra form field mark=O, then the server places X and the status line reads "O's turn".
- Given a request that omits the cell field, when it is processed, then the board is unchanged and the page shows the inline error message "Please choose a cell."

_Source: Q2_
### REQ-17 Server-rendered HTML only (must)

The system shall deliver every game state as a complete server-rendered HTML page in response to a form POST, without requiring client-side JavaScript.

Acceptance criteria:

- Given JavaScript is disabled in the browser, when the player submits a move, then the board updates and the status line changes.
- Given any accepted move, when the response is inspected, then it is HTTP 200 with Content-Type text/html and contains the full page markup.

_Source: Q1_
### REQ-18 Recover from missing session (should)

The system shall start a new game when a request arrives with an expired, unknown, or absent session cookie.

Acceptance criteria:

- Given a request carrying an unknown session cookie, when it is processed, then the response is HTTP 200 with an empty board and the status line "X's turn".
- Given a request carrying an unknown session cookie, when it is processed, then no error message is displayed.

_Source: Q9, assumption_
### REQ-26 Reload preserves game state (must)

The system shall render the current board and status line when a player requests the application root with a valid session cookie for a game that is in progress or finished.

Acceptance criteria:

- Given a game in progress with X in row 1 column 1 and O's turn, when the player requests the application root, then the board shows X in row 1 column 1 and the status line reads "O's turn".
- Given a finished game showing "X wins", when the player requests the application root, then the board still shows the winning line and the status line reads "X wins".

_Source: Q2, Q4, AI review_
### REQ-27 Reject out-of-range cell (should)

The system shall reject a move whose cell coordinates fall outside the 3×3 board, leaving the board and the active player unchanged.

Acceptance criteria:

- Given it is X's turn, when a request submits row 4 column 1, then the board is unchanged and the status line still reads "X's turn".
- Given an out-of-range move, when it is processed, then the page shows an inline error message.

_Source: description, AI review_
### REQ-28 Count valid moves (must)

The system shall increment the move counter by one after each accepted move and leave it unchanged after any rejected move.

Acceptance criteria:

- Given a new game with the move counter at 0, when X places a mark in an empty cell, then the move counter reads 1.
- Given the move counter reads 3, when the player submits a move for an occupied cell, then the move counter still reads 3.
- Given the game has ended with the move counter at 9, when the player submits a move, then the move counter still reads 9.

_Source: developer request_
### REQ-29 Display move counter (must)

The system shall display the current move counter value on the game page alongside the board and the status line.

Acceptance criteria:

- Given a new game, when the page is rendered, then the page shows the move counter with the value 0.
- Given X has made three accepted moves and O has made two, when the page is rendered, then the displayed move counter reads 5.
- Given the move counter is rendered, when the markup is inspected, then it is exposed with a text label identifying it as the move count.

_Source: developer request_
### REQ-30 Reset move counter on new game (must)

The system shall reset the move counter to zero whenever a new game starts, including when the player activates the restart control.

Acceptance criteria:

- Given a game in progress with the move counter at 4, when the player activates Restart, then the displayed move counter reads 0 and the status line reads "X's turn".
- Given a finished game with the move counter at 9, when the player activates Restart, then the displayed move counter reads 0.
- Given a request carrying an unknown session cookie, when it is processed, then the displayed move counter reads 0.

_Source: developer request_

## Non-functional requirements

### REQ-19 Keyboard-operable board (should)

The system shall make every cell and the restart control reachable and activatable using only the keyboard.

Acceptance criteria:

- Given the page has loaded, when the player presses Tab repeatedly, then focus moves through all nine cells and the restart control in a visible focus state.
- Given focus is on an empty cell, when the player presses Enter or Space, then the move is submitted and the board re-renders.

_Source: Q6_
### REQ-20 Accessible labels (should)

The system shall provide a text label for every cell and for the status line that identifies its position and content.

Acceptance criteria:

- Given an empty board, when the markup is inspected, then each cell exposes the label "Row <r>, column <c>, empty".
- Given X occupies row 1 column 1, when the markup is inspected, then that cell exposes the label "Row 1, column 1, X".
- Given the status line is rendered, when the markup is inspected, then it is exposed as a live region containing the current turn or result text.

_Source: Q6_
### REQ-21 Unit tests for game logic (must)

The system shall include automated unit tests covering move placement, turn alternation, all win lines, draws, invalid moves, and the move counter.

Acceptance criteria:

- Given the test suite is run with pytest, when execution completes, then all game-logic unit tests pass and exit code is 0.
- Given the game-logic test suite, when it is inspected, then it contains at least one test for each of: horizontal win, vertical win, diagonal win, draw, occupied-cell rejection, and post-game rejection.
- Given the game-logic test suite, when it is inspected, then it contains tests asserting that the move counter increments on a valid move, is unchanged on an invalid move, and resets to zero on a new game.

_Source: Q5, developer request_
### REQ-22 Route tests (must)

The system shall include automated tests for the HTTP routes that render the board, submit a move, and restart the game.

Acceptance criteria:

- Given the route test suite is run, when execution completes, then tests for GET /, POST move, and POST restart all pass.
- Given the route test suite, when it is inspected, then it contains a test asserting that an occupied-cell move returns HTTP 200 with the error message "That cell is already taken."

_Source: Q5_
### REQ-23 Response time (should)

The system shall render and return a game page within 200 milliseconds for at least 95% of requests under a single concurrent user on a development machine.

Acceptance criteria:

- Given the application is running locally, when 100 sequential move requests are timed, then the 95th percentile server response time is at most 200 milliseconds.
- Given a single move request, when it is timed, then the server responds within 500 milliseconds.

_Source: assumption_
### REQ-24 Separated game logic (should)

The system shall keep the game rules in a pure Python module that has no dependency on the web framework or on HTTP request objects.

Acceptance criteria:

- Given the game-logic module, when it is imported in a plain Python interpreter, then the import succeeds without the web framework being installed.
- Given the game-logic module, when its source is inspected, then it contains no references to request, response, session, or routing objects.

_Source: description, Q5_
### REQ-25 Single-command deployment (must)

The system shall start with a single documented command and shall require no database or external service.

Acceptance criteria:

- Given a clean environment with the dependencies from requirements.txt installed, when the documented start command is run, then the application serves the board at http://localhost:5000/ within 5 seconds.
- Given the application is running, when its configuration is inspected, then no database connection string or third-party service credential is required.

_Source: description, Q9_

## Assumptions

- The application is served on port 5000 by default and is accessed at http://localhost:5000/ during development.
- The Python backend uses a minimal web framework (Flask) with signed cookie sessions; no server-side session store is used.
- Session state is held in memory and in the signed cookie; in-progress games are lost on server restart or cookie expiry, which the developer accepted.
- A move is submitted as a form POST containing the target cell coordinates; the mark is never taken from the client.
- The restart control is a form POST to a dedicated restart route.
- Error messages are rendered inline on the same page as the board, not on a separate error page.
- The 200 ms performance target is measured server-side on a single development machine with one concurrent user.
- Automated tests are run with pytest and are part of the initial delivery.
- The move counter counts the total number of marks placed in the current game by both players, so its value ranges from 0 to 9.
- The move counter is stored in the same server-side session state as the board and is rendered as text near the status line.

## Out of scope

- User accounts, login, or player profiles.
- Any database or persistent storage of games or results.
- AI or computer opponent.
- Network or online multiplayer between devices.
- Score keeping, statistics, or match history.
- Client-side JavaScript framework or single-page application behaviour.
- Undo, hint, or replay features.
- Internationalisation and theming options.
- Rate limiting, CSRF tokens beyond framework defaults, and production hardening such as HTTPS termination.
