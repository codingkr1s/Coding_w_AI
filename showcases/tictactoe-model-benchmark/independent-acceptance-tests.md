# Independent acceptance tests (FROZEN before the first run)

The implementation is [`scripts/acceptance.cjs`](scripts/acceptance.cjs). It is a black-box test of the running
application through its real browser UI (headless Microsoft Edge, `puppeteer-core`). It judges only what a player can
see: the marks on the 9 squares, the status text and the move counter. It never reads private game state.

- **Isolation:** every check runs in a fresh browser context (new cookies and storage) on a freshly loaded page. If an
  application keeps one server-wide game and the board is not empty, the check presses Restart before it starts.

| # | Check (initial game) | How it is observed |
|---|---|---|
| A1 | A new game starts with an empty 3×3 board | 9 cells, all empty |
| A2 | X is the starting player | the first click on the centre shows X |
| A3 | A valid move places the correct mark | exactly that cell shows X |
| A4 | Valid moves alternate | 2nd move shows O, 3rd move shows X |
| A5 | An occupied square cannot be overwritten | clicking the X square as O leaves X, and no other mark appears |
| A6 | An invalid move does not switch players | the next valid move after the rejected one shows O |
| A7 | Horizontal win | X: 1-2-3 (O: 4-5); the status names X as the winner |
| A8 | Vertical win | X: 1-4-7 (O: 2-3); the status names X as the winner |
| A9 | Both diagonals | X: 1-5-9 and, in a new game, X: 3-5-7; both show X as the winner |
| A10 | A full board without a winner is a draw | X1 O2 X3 O5 X4 O6 X8 O7 X9; the status says draw/tie and no winner |
| A11 | No moves after the game ends | after X wins, clicking square 9 leaves it empty |
| A12 | Restart clears the board, X starts | after Restart: 9 empty squares, then the next click shows X |

| # | Check (after maintenance) | How it is observed |
|---|---|---|
| A13 | The counter starts at 0 | a number next to "move(s)" on a fresh page is 0 |
| A14 | Every valid move adds 1 | 1 after the first move, 2 after the second |
| A15 | An invalid move adds nothing | still 2 after clicking an occupied square |
| A16 | Restart resets the counter | 0 after Restart |

**Recognition (fixed patterns, same for every run).**

| What | Pattern |
|---|---|
| Win | `X`/`O` near "win/wins/won/winner" |
| Draw | "draw/tie/stalemate/nobody wins/no winner" |
| Counter | a number next to "move(s)" |
| Restart | a control labelled restart/new game/reset/play again |
| Board | 9 sibling clickable elements |

**Interface adapters.** An application whose controls are not found automatically may get an adapter. The adapter
only names CSS selectors for the board, restart, status or counter; it never changes an expectation. Every adapter
used is listed in the results. A check that cannot run (application not reachable, no board, no counter) is
reported as **NOT_EXECUTED** and never counted as passed.

**Self-test before the runs.** Against an isolated container of an existing, unrelated Tic-Tac-Toe image (not a
benchmark project), A1–A12 passed 12/12 and A13–A16 were correctly NOT_EXECUTED (that app has no counter).
