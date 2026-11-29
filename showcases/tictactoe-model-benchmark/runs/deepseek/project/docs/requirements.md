# Requirements: benchmark-tictactoe-deepseek

A small server-rendered Tic-Tac-Toe web game for two players sharing one device and one browser. Players alternate placing X and O on a 3×3 board; the app detects wins and draws, blocks invalid moves with an inline error, highlights the winning line, shows a visible move counter, and offers an always-available Restart button. The Python logic is deliberately minimal (1–3 classes) with plain hand-written CSS and no external services, so it is easy to test, deploy, and modify.

## User roles

- **Player**: A person using the browser to place X or O marks on the shared board, to read the move counter, and to restart the game. Both players on the device share this single role.

## Functional requirements

### REQ-1 Render 3×3 board (must)

The system shall render a 3×3 grid of nine empty cells when a new game is displayed.

Acceptance criteria:

- Given a freshly started game, when the player requests the page, then the response HTML contains exactly nine cell elements arranged in three rows of three.
- Given a freshly started game, when the page is rendered, then all nine cells are empty and the status message reads "X's turn".

_Source: description, Q1_
### REQ-2 Place a mark (must)

The system shall place the current player's mark in the selected cell when the player submits a move on an empty cell.

Acceptance criteria:

- Given a new game, when the player submits a move for row 1 column 1, then the rendered board shows "X" in that cell.
- Given a new game, when the player submits a move for row 3 column 2, then the rendered board shows "X" in row 3 column 2 and the other eight cells remain empty.

_Source: description_
### REQ-3 Alternate turns (must)

The system shall alternate the active mark between X and O after each accepted move, starting with X.

Acceptance criteria:

- Given a new game, when the first move is accepted, then the status message reads "O's turn".
- Given it is O's turn, when O's move is accepted, then the status message reads "X's turn".
- Given three accepted moves in a row, when the board is rendered, then the marks appear as X, O, X in the order played.

_Source: description_
### REQ-4 Reject occupied cell (must)

The system shall reject a move targeting a cell that already contains a mark, leaving the board and the active turn unchanged.

Acceptance criteria:

- Given cell row 1 column 1 contains X, when O submits a move for row 1 column 1, then an inline error reading "That cell is already taken." is shown above the board.
- Given cell row 1 column 1 contains X, when O submits a move for row 1 column 1, then the board still shows X in that cell and the status still reads "O's turn".

_Source: description, Q6_
### REQ-5 Reject move after game over (must)

The system shall reject any move submitted after the game has been won or drawn, leaving the board unchanged.

Acceptance criteria:

- Given X has won the game, when O submits a move for an empty cell, then an inline error reading "The game has ended. Press Restart to play again." is shown above the board.
- Given the game ended in a draw, when a player submits a move, then the board is unchanged and the status still reports the draw.

_Source: Q6_
### REQ-6 Detect a win (must)

The system shall declare a winner when a player occupies three cells in a row, column, or diagonal.

Acceptance criteria:

- Given X occupies row 1 columns 1 and 2, when X plays row 1 column 3, then the status message reads "X wins!".
- Given O occupies column 2 rows 1 and 2, when O plays column 2 row 3, then the status message reads "O wins!".
- Given X occupies row 1 column 1 and row 3 row 3, when X plays row 2 column 2, then the status message reads "X wins!".

_Source: description_
### REQ-7 Detect a draw (must)

The system shall declare a draw when all nine cells are filled and no player has three in a row.

Acceptance criteria:

- Given eight cells are filled with no winner, when the ninth cell is filled and no line is complete, then the status message reads "It's a draw!".
- Given the game ended in a draw, when the page is rendered, then no cell is marked as part of a winning line.

_Source: description_
### REQ-8 Highlight winning cells (should)

The system shall visually highlight the three cells forming the winning line when a game is won.

Acceptance criteria:

- Given X wins on the top row, when the page is rendered, then the three top-row cells carry the CSS class "winning".
- Given X wins on the top row, when the page is rendered, then the other six cells do not carry the CSS class "winning".
- Given the game is still in progress, when the page is rendered, then no cell carries the CSS class "winning".

_Source: Q3_
### REQ-9 Restart the game (must)

The system shall provide a Restart control that is visible at all times and resets the game to an empty board with X to move.

Acceptance criteria:

- Given a game in progress, when the player activates Restart, then all nine cells are empty and the status reads "X's turn".
- Given a finished game with a highlighted winning line, when the player activates Restart, then no cell is highlighted and no error message is shown.
- Given a new game, when the page is rendered, then the Restart control is present.

_Source: description, Q7_
### REQ-10 Show game status (must)

The system shall display a status message that reports either the active player's turn or the final result of the game.

Acceptance criteria:

- Given a game in progress, when the page is rendered, then the status message names the active mark ("X's turn" or "O's turn").
- Given a finished game, when the page is rendered, then the status message reports the winner or the draw instead of a turn.

_Source: Q3, description_
### REQ-11 POST-redirect-GET moves (must)

The system shall process moves and restarts as HTML form POST requests and respond with a redirect to the board page.

Acceptance criteria:

- Given a valid move, when the form is submitted, then the server responds with HTTP 303 and a Location header pointing at the board page.
- Given a rejected move, when the form is submitted, then the server responds with HTTP 303 and the error message is visible on the redirected page.
- Given the board page is loaded, when the HTML is inspected, then each cell is a submit control inside a form element and no JavaScript is required to play.

_Source: Q1, Q6_
### REQ-12 Single shared game state (must)

The system shall keep exactly one game in memory, shared by all visitors, so that any visitor sees the same board.

Acceptance criteria:

- Given visitor A places X in row 1 column 1, when visitor B loads the board page, then visitor B sees X in row 1 column 1.
- Given visitor A activates Restart, when visitor B loads the board page, then visitor B sees an empty board with "X's turn".

_Source: Q2_
### REQ-13 Reject malformed cell input (should)

The system shall reject move requests whose cell identifier is missing, non-numeric, or outside the range 0–8, leaving the board unchanged.

Acceptance criteria:

- Given a game in progress, when a move is submitted with cell value "abc", then an inline error reading "Invalid move." is shown and the board is unchanged.
- Given a game in progress, when a move is submitted with cell value "9", then an inline error reading "Invalid move." is shown and the board is unchanged.
- Given a game in progress, when a move is submitted with no cell value, then an inline error reading "Invalid move." is shown and the board is unchanged.

_Source: assumption_
### REQ-19 Clear inline error message (should)

The system shall show the inline error message only on the page rendered immediately after the rejected request and clear it when the next accepted move or restart is processed.

Acceptance criteria:

- Given a rejected move showed an error, when the next accepted move is processed, then the board page shows no error message.
- Given a rejected move showed an error, when the player activates Restart, then the board page shows no error message.

_Source: Q6, REQ-11, AI review_
### REQ-20 Visible move counter (must)

The system shall display a visible move counter that starts at zero, increments by one after each accepted move, remains unchanged after each rejected move, and resets to zero when a new game starts.

Acceptance criteria:

- Given a new game, when the board page is rendered, then a visible move counter reading "Moves: 0" is shown alongside the board.
- Given a game in progress whose counter reads 2, when a valid move is accepted, then the counter reads 3 on the redirected board page.
- Given a game in progress whose counter reads 2, when a move is rejected as invalid, occupied, or after game over, then the counter still reads 2.
- Given a finished game whose counter reads 5, when the player activates Restart, then the counter reads 0.

_Source: developer request_

## Non-functional requirements

### REQ-14 No external asset requests (must)

The system shall serve all styling from its own origin and shall not reference any external CSS, font, script, or image URL.

Acceptance criteria:

- Given the board page is loaded, when the HTML is inspected, then it contains no resource URL beginning with "http://" or "https://" other than the app's own origin.
- Given the app is running with no internet access, when the board page is loaded, then the page renders fully styled.

_Source: Q5_
### REQ-15 Unit tests for game logic (must)

The system shall include a pytest test suite that exercises the game rules independently of the HTTP layer.

Acceptance criteria:

- Given the repository is checked out, when "pytest" is run, then the suite completes with exit code 0.
- Given the test suite, when it is inspected, then it contains at least one test each for a win, a draw, an occupied-cell rejection, and a move after game over.
- Given the test suite is run, when it executes, then no test starts an HTTP server or opens a browser.

_Source: Q4_
### REQ-16 Minimal class structure (should)

The system shall implement the game rules in a single module using no more than three classes, with no dependency on the web framework inside that module.

Acceptance criteria:

- Given the source tree, when the game-rules module is inspected, then it defines at most three classes and imports no web framework.
- Given the game-rules module, when it is imported in a plain Python interpreter, then the import succeeds without a running server.

_Source: description_
### REQ-17 Simple deployment (must)

The system shall run as a single process with no database, no account system, and no configuration beyond an optional port, started by one documented command.

Acceptance criteria:

- Given a machine with Python and the declared dependencies installed, when the documented start command is run, then the app serves the board page on the default port.
- Given the app is running, when its configuration is inspected, then no database connection string or credential is required.

_Source: description_
### REQ-18 Responsive page rendering (should)

The system shall return the redirect response to a move request within 500 milliseconds and the redirected board page within 500 milliseconds under normal single-user load.

Acceptance criteria:

- Given the app is running locally, when ten consecutive move requests are timed, then each redirect response completes in under 500 milliseconds.
- Given the app is running locally, when the board page reached after a move is timed, then it renders fully in under 500 milliseconds.

_Source: assumption, AI review_

## Assumptions

- The web layer uses a minimal Python HTTP framework (e.g. Flask) or the standard library; the exact choice is left to the developer.
- The app listens on port 8000 by default and the port is configurable via an environment variable.
- Game state is held in process memory and is lost when the server restarts; no persistence is required.
- Because one global game is shared (Q2), concurrent visitors intentionally share and can interfere with the same board; this is accepted for the first version.
- Error messages use the exact wording given in the acceptance criteria ("That cell is already taken.", "The game has ended. Press Restart to play again.", "Invalid move.").
- The winning highlight is implemented as a CSS class named "winning" styled in the app's own stylesheet.
- Restart is submitted as a POST form and follows the same redirect pattern as moves.
- Cell identifiers are integers 0–8 in row-major order in the form payload.
- No accessibility conformance level (e.g. WCAG) was requested; basic semantic HTML is used but not audited.
- The move counter is rendered as visible text next to the status message and counts accepted moves only, so it always equals the number of marks currently on the board.

## Out of scope

- AI or computer opponent
- Networked or same-device-over-network multiplayer with separate player sessions
- User accounts, login, or profiles
- Database or any persistent storage of games
- Statistics, score tracking, or win counts
- Undo, redo, or move history
- Client-side JavaScript, animations, or sound effects
- External CSS frameworks, web fonts, or CDN assets
- Browser-based end-to-end or integration test suite
- Configurable board size or game variants
- Internationalisation or multiple languages
