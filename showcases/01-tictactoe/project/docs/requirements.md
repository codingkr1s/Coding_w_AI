# Requirements: Tic Tac Toe

A small server-rendered web Tic-Tac-Toe game for two players sharing one device and one browser. Players alternate placing X and O on a 3×3 board via form POSTs; the Python backend holds the board in a server-side session cookie, detects wins and draws, rejects invalid moves, and offers a restart button. The app is intentionally minimal: no database, accounts, AI, networking, statistics, or external assets, with unit tests covering the game logic only.

## User roles

- **Player**: A person taking a turn on the shared device; both players use the same role and the same browser session, alternating as X and O.

## Functional requirements

### REQ-1 Render 3×3 board (must)

The system shall render a 3×3 grid of nine empty square controls plus a restart button when a player opens the game page with no existing game.

Acceptance criteria:

- Given a browser with no session cookie, when the player requests the game page, then the response is HTTP 200 and contains exactly nine empty square controls and one restart button.
- Given the game page is rendered, when the HTML is inspected, then each square control is labelled with its position 1 through 9.

_Source: description, Q1_
### REQ-2 X moves first (must)

The system shall start every new game with X as the player to move.

Acceptance criteria:

- Given a newly created game, when the page is rendered, then the status text reads "X's turn".
- Given a newly created game, when the first valid move is submitted, then the mark placed on that square is X.

_Source: description, Q3_
### REQ-3 Place mark on empty square (must)

The system shall place the current player's mark on the submitted square when that square is empty and the game is in progress.

Acceptance criteria:

- Given an empty square 5 and X to move, when the player submits a move for square 5, then the re-rendered board shows X in square 5.
- Given a valid move is accepted, when the response is returned, then the response is HTTP 200 and the board state is stored in the session.

_Source: description, Q2_
### REQ-4 Alternate turns (must)

The system shall alternate the player to move between X and O after each accepted move.

Acceptance criteria:

- Given X has just placed a mark, when the board is re-rendered, then the status text reads "O's turn".
- Given O has just placed a mark, when the board is re-rendered, then the status text reads "X's turn".

_Source: description_
### REQ-5 Reject occupied square (must)

The system shall reject a move to a square that already holds a mark, leaving the board unchanged and returning HTTP 400 with an inline notice.

Acceptance criteria:

- Given square 5 holds X, when a move for square 5 is submitted, then the response is HTTP 400 and the board still shows X in square 5.
- Given square 5 holds X, when a move for square 5 is submitted, then the page shows the inline notice "That square is taken".
- Given an occupied-square move is rejected, when the page is re-rendered, then the player to move is unchanged.

_Source: Q6_
### REQ-6 Reject move after game end (must)

The system shall reject any move submitted after the game has been won or drawn, leaving the board unchanged and returning HTTP 400 with an inline notice.

Acceptance criteria:

- Given X has won the game, when a move for an empty square is submitted, then the response is HTTP 400 and the board is unchanged.
- Given the game has ended, when a move is submitted, then the page shows the inline notice "The game is over. Press Restart to play again."

_Source: Q6_
### REQ-7 Reject invalid square identifier (must)

The system shall reject a move whose square identifier is missing or outside the range 1 to 9, returning HTTP 400 with an inline notice.

Acceptance criteria:

- Given a game in progress, when a move with square identifier 0 is submitted, then the response is HTTP 400 and the board is unchanged.
- Given a game in progress, when a move with no square identifier is submitted, then the response is HTTP 400 and the page shows the inline notice "Invalid move".
- Given a game in progress, when a move with square identifier "abc" is submitted, then the response is HTTP 400 and the board is unchanged.

_Source: assumption_
### REQ-8 Detect win (must)

The system shall detect a win when a player occupies three squares in a row, column, or diagonal, and shall end the game with that player as the winner.

Acceptance criteria:

- Given X occupies squares 1 and 2, when X places a mark in square 3, then the status text reads "X wins".
- Given O occupies squares 3, 5 and 7, when O places the final mark of that diagonal, then the status text reads "O wins".
- Given a game has been won, when the board is re-rendered, then no further move is accepted.

_Source: description_
### REQ-9 Detect draw (must)

The system shall detect a draw when all nine squares are filled and no player has three in a row, column, or diagonal.

Acceptance criteria:

- Given eight squares are filled with no winner, when the ninth square is filled, then the status text reads "Draw".
- Given the game is a draw, when a further move is submitted, then the response is HTTP 400 and the board is unchanged.

_Source: description_
### REQ-10 Restart game (must)

The system shall clear the board and status and set X to move when the restart button is submitted.

Acceptance criteria:

- Given a game in progress with several marks placed, when the restart button is submitted, then the re-rendered board shows nine empty squares.
- Given a finished game, when the restart button is submitted, then the status text reads "X's turn".
- Given a restart is performed, when the next move is submitted, then the mark placed is X.

_Source: description, Q3_
### REQ-11 Server-side session state (must)

The system shall store the board and game status in a server-side session identified by a cookie, without using a database.

Acceptance criteria:

- Given a player has made a move, when the next request is sent with the same session cookie, then the board shown includes that move.
- Given the application is running, when its configuration is inspected, then no database connection or persistent store is configured.

_Source: Q2_
### REQ-12 New game for unknown session (should)

The system shall create a fresh game with an empty board and X to move when a request arrives without a valid session.

Acceptance criteria:

- Given a request with no session cookie, when the game page is requested, then the response is HTTP 200 with an empty board and status "X's turn".
- Given a request with a tampered or unreadable session cookie, when the game page is requested, then the response is HTTP 200 with an empty board and status "X's turn".

_Source: assumption_

## Non-functional requirements

### REQ-13 Playable without JavaScript (must)

The system shall be fully playable with JavaScript disabled in the browser.

Acceptance criteria:

- Given a browser with JavaScript disabled, when a player submits a move, then the board updates and the turn alternates.
- Given a browser with JavaScript disabled, when the page is loaded, then no script tag is required for any game action.

_Source: Q1_
### REQ-14 Self-contained assets (must)

The system shall serve all CSS and other assets from the application itself and shall make no external network requests when rendering the page.

Acceptance criteria:

- Given the application is running with outbound network access blocked, when the game page is loaded, then the page renders with its styling applied.
- Given the rendered page HTML, when it is inspected, then it contains no references to external CDNs, remote fonts, or third-party scripts.

_Source: Q5_
### REQ-15 Unit tests for game logic (must)

The system shall include an automated unit test suite covering the game logic, runnable with a single command.

Acceptance criteria:

- Given the repository is checked out, when the documented test command is run, then the suite completes with exit code 0.
- Given the test suite, when it is inspected, then it contains cases for win detection, draw detection, turn alternation, occupied-square rejection, and move-after-end rejection.

_Source: Q4_
### REQ-16 Minimal class structure (should)

The system shall implement its Python game logic in no more than three classes.

Acceptance criteria:

- Given the Python source files, when the class definitions are counted, then there are at most three classes.
- Given the Python source files, when they are inspected, then no game rule logic is duplicated between the web layer and the game logic.

_Source: description_
### REQ-17 Container deployment (should)

The system shall be deployable as a single container that serves the game on one HTTP port.

Acceptance criteria:

- Given the container image is built, when the container is started, then the game page is reachable at the configured port within 10 seconds.
- Given the container is running, when the game page is requested, then the response is HTTP 200 without any additional services.

_Source: description, Q5_
### REQ-18 Response time (should)

The system shall render a move response within 500 milliseconds at the 95th percentile under a single-user local load.

Acceptance criteria:

- Given the application is running locally, when 100 sequential move requests are timed, then at least 95 of them complete in under 500 milliseconds.
- Given a move request is submitted, when the response is returned, then the response body is a complete rendered page.

_Source: assumption_

## Assumptions

- The Python web framework is left to the developer (e.g. Flask); the requirements only constrain behaviour.
- Squares are identified by numbers 1 to 9 in reading order (top-left to bottom-right).
- The session cookie is signed or opaque so the board cannot be forged by the client; a tampered cookie yields a fresh game rather than an error.
- One game exists per session; opening a second tab shares the same game state.
- Status text values are "X's turn", "O's turn", "X wins", "O wins", and "Draw".
- The restart button submits a form POST to the server rather than resetting client-side.
- Invalid-move notices are rendered inline on the same page and do not require a separate error page.
- The 500 ms response-time target applies to a single-user local deployment, not to production-scale load.

## Out of scope

- AI or computer opponent
- Networked multiplayer between devices
- User accounts, login, or authentication
- Database or any persistent storage
- Statistics, score tracking, or move counter
- Undo, hint, or replay features
- Animations, sound effects, or client-side JavaScript game logic
- External CDNs, remote fonts, or third-party UI libraries
- Internationalisation or theming
- Integration or end-to-end browser tests
