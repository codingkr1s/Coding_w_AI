import random
import secrets
import sqlite3
from datetime import datetime, timezone

from battleships_hot_seat.models import (
    Attack,
    AttackResult,
    Coordinate,
    Game,
    GameStatus,
    Orientation,
    Player,
    Ship,
)
from battleships_hot_seat.repositories import (
    AttackRepository,
    GameRepository,
    StatisticsRepository,
)


class GameServiceError(Exception):
    '''Base class for service errors.

    [wingman: REQ-25]
    '''

    status_code = 400

    def __init__(self, message: str, status_code: int | None = None) -> None:
        '''Create an error with a human-readable message.

        [wingman: REQ-25]
        '''
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class ValidationError(GameServiceError):
    '''Raised when input validation fails.

    [wingman: REQ-1]
    '''


class PlacementError(GameServiceError):
    '''Raised when a placement action is not allowed.

    [wingman: REQ-4]
    '''


class GameError(GameServiceError):
    '''Raised when a game action is not allowed.

    [wingman: REQ-8]
    '''


class NotFound(GameServiceError):
    '''Raised when a requested resource does not exist.

    [wingman: REQ-16]
    '''

    status_code = 404


class Forbidden(GameServiceError):
    '''Raised when a token is not allowed to perform an action.

    [wingman: REQ-14]
    '''

    status_code = 403


class GameRules:
    '''Pure game rules for Battleships.

    [wingman: class:GameRules REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-7 REQ-9 REQ-10 REQ-11 REQ-22]
    '''

    def __init__(self, board_size: int = 8, fleet_lengths: list[int] | None = None) -> None:
        '''Create the rules with the standard board and fleet.

        [wingman: REQ-1]
        '''
        self.board_size = board_size
        self.fleet_lengths = list(fleet_lengths) if fleet_lengths is not None else [2, 3, 3, 4, 5]

    def validate_player_names(self, player1_name: str, player2_name: str) -> str | None:
        '''Validate the two player display names.

        [wingman: REQ-1]
        '''
        name1 = (player1_name or '').strip()
        name2 = (player2_name or '').strip()
        if not name1 or not name2:
            return 'Both player names are required'
        if len(name1) > 20 or len(name2) > 20:
            return 'Names must be 20 characters or fewer'
        return None

    def cells_for(self, length: int, start: Coordinate, orientation: Orientation) -> list[Coordinate]:
        '''Compute the cells a ship would occupy.

        [wingman: REQ-2]
        '''
        if length < 1:
            return []
        cells: list[Coordinate] = []
        for offset in range(length):
            if orientation == Orientation.HORIZONTAL:
                cells.append(Coordinate(start.row, start.col + offset))
            else:
                cells.append(Coordinate(start.row + offset, start.col))
        return cells

    def validate_placement(
        self,
        ships: list[Ship],
        length: int,
        start: Coordinate,
        orientation: Orientation,
    ) -> str | None:
        '''Validate a ship placement against the board and existing ships.

        [wingman: REQ-4]
        '''
        if length < 1:
            return 'Ship does not fit on the board'
        cells = self.cells_for(length, start, orientation)
        if any(not cell.is_on_board(self.board_size) for cell in cells):
            return 'Ship does not fit on the board'
        occupied = set()
        for ship in ships:
            for cell in ship.occupied_cells():
                occupied.add((cell.row, cell.col))
        if any((cell.row, cell.col) in occupied for cell in cells):
            return 'Ships cannot overlap'
        return None

    def remaining_fleet_lengths(self, ships: list[Ship]) -> list[int]:
        '''Return the fleet lengths still to be placed.

        [wingman: REQ-2 REQ-5]
        '''
        remaining = list(self.fleet_lengths)
        for ship in ships:
            if ship.length in remaining:
                remaining.remove(ship.length)
        return remaining

    def validate_fleet_complete(self, ships: list[Ship]) -> str | None:
        '''Validate that a fleet contains exactly the required ships.

        [wingman: REQ-2 REQ-5 REQ-11]
        '''
        if len(ships) < 5:
            return 'Place all 5 ships before confirming'
        if sorted(ship.length for ship in ships) != sorted(self.fleet_lengths):
            return 'Fleet must consist of ships of lengths 2, 3, 3, 4 and 5'
        return None

    def generate_fleet(self) -> list[tuple[int, Coordinate, Orientation]]:
        '''Generate a complete valid fleet at random.

        [wingman: REQ-3]
        '''
        for _ in range(1000):
            placed: list[Ship] = []
            success = True
            for length in self.fleet_lengths:
                for _ in range(200):
                    orientation = random.choice(list(Orientation))
                    row = random.randrange(self.board_size)
                    col = random.randrange(self.board_size)
                    start = Coordinate(row, col)
                    if self.validate_placement(placed, length, start, orientation) is None:
                        placed.append(
                            Ship(
                                id=0,
                                player_id=0,
                                length=length,
                                row=row,
                                col=col,
                                orientation=orientation,
                                sunk=False,
                            )
                        )
                        break
                else:
                    success = False
                    break
            if success:
                return [
                    (ship.length, Coordinate(ship.row, ship.col), ship.orientation)
                    for ship in placed
                ]
        raise RuntimeError('Unable to generate a valid fleet')

    def resolve_attack(self, ships: list[Ship], target: Coordinate) -> AttackResult:
        '''Resolve an attack against a fleet.

        [wingman: REQ-7]
        '''
        for ship in ships:
            for cell in ship.occupied_cells():
                if cell.row == target.row and cell.col == target.col:
                    return AttackResult.HIT
        return AttackResult.MISS

    def mark_sunk_ships(self, ships: list[Ship], attacks: list[Attack]) -> list[Ship]:
        '''Mark ships whose every cell has been hit and return them.

        [wingman: REQ-10]
        '''
        hits_by_player: dict[int, set[tuple[int, int]]] = {}
        for attack in attacks:
            hits_by_player.setdefault(attack.target_player_id, set()).add((attack.row, attack.col))
        sunk: list[Ship] = []
        for ship in ships:
            hits = hits_by_player.get(ship.player_id, set())
            cells = ship.occupied_cells()
            is_sunk = bool(cells) and all((cell.row, cell.col) in hits for cell in cells)
            ship.sunk = is_sunk
            if is_sunk:
                sunk.append(ship)
        return sunk

    def is_fleet_destroyed(self, ships: list[Ship], attacks: list[Attack]) -> bool:
        '''Return True when every ship cell of the fleet has been hit.

        [wingman: REQ-11]
        '''
        if not ships:
            return False
        hits_by_player: dict[int, set[tuple[int, int]]] = {}
        for attack in attacks:
            hits_by_player.setdefault(attack.target_player_id, set()).add((attack.row, attack.col))
        for ship in ships:
            hits = hits_by_player.get(ship.player_id, set())
            for cell in ship.occupied_cells():
                if (cell.row, cell.col) not in hits:
                    return False
        return True

    def next_player_id(self, players: list[Player], current_player_id: int) -> int:
        '''Return the id of the other player.

        [wingman: REQ-9]
        '''
        for player in players:
            if player.id != current_player_id:
                return player.id
        raise ValueError('Other player not found')


class GameService:
    '''Application service orchestrating the Battleships game lifecycle.

    [wingman: class:GameService REQ-1 REQ-2 REQ-3 REQ-4 REQ-5 REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-11 REQ-12 REQ-13 REQ-14 REQ-15 REQ-16 REQ-17 REQ-18 REQ-20 REQ-24 REQ-26 REQ-27 REQ-28 REQ-29 REQ-30 REQ-31 REQ-32]
    '''

    def __init__(
        self,
        game_repository: GameRepository,
        attack_repository: AttackRepository,
        rules: GameRules | None = None,
        statistics_repository: StatisticsRepository | None = None,
    ) -> None:
        '''Create the service with its repositories and rules.

        [wingman: REQ-1]
        '''
        self.game_repository = game_repository
        self.attack_repository = attack_repository
        self.rules = rules if rules is not None else GameRules()
        if statistics_repository is None:
            connection = getattr(game_repository, "_connection", None)
            statistics_repository = StatisticsRepository(connection)
        self.statistics_repository = statistics_repository

    def create_game(self, player1_name: str, player2_name: str) -> Game:
        '''Create a new game in the placing phase.

        [wingman: REQ-1 REQ-20 REQ-27]
        '''
        error = self.rules.validate_player_names(player1_name, player2_name)
        if error is not None:
            raise ValidationError(error)
        name1 = player1_name.strip()
        name2 = player2_name.strip()
        game_id = secrets.token_urlsafe(16)
        now = datetime.now(timezone.utc)
        game = Game(
            id=game_id,
            status=GameStatus.PLACING,
            current_player_id=None,
            pending_handover_player_id=None,
            winner_id=None,
            created_at=now,
        )
        players = [
            Player(
                id=0,
                game_id=game_id,
                name=name1,
                token=secrets.token_urlsafe(32),
                turn_order=1,
                fleet_confirmed=False,
            ),
            Player(
                id=0,
                game_id=game_id,
                name=name2,
                token=secrets.token_urlsafe(32),
                turn_order=2,
                fleet_confirmed=False,
            ),
        ]
        created = self.game_repository.create(game, players)
        loaded_players = self.game_repository.find_players(game_id)
        if loaded_players:
            created.current_player_id = loaded_players[0].id
            self.game_repository.save_game(created)
        return created

    def place_ship(
        self,
        game_id: str,
        token: str,
        length: int,
        row: int,
        col: int,
        orientation: Orientation,
    ) -> Ship:
        '''Place one ship for the authenticated player.

        [wingman: REQ-2 REQ-4 REQ-5 REQ-11 REQ-26 REQ-27]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        player = self.authenticate(game_id, token)
        if (
            game.status != GameStatus.PLACING
            or game.pending_handover_player_id is not None
            or game.current_player_id != player.id
        ):
            raise PlacementError('It is not your turn to place')
        if player.fleet_confirmed:
            raise PlacementError('Your fleet is locked')
        ships = self.game_repository.find_ships(player.id)
        remaining = self.rules.remaining_fleet_lengths(ships)
        if len(ships) >= 5 or length not in remaining:
            raise PlacementError('Ship length is not available in the remaining fleet')
        orientation = self._coerce_orientation(orientation)
        start = Coordinate(row, col)
        error = self.rules.validate_placement(ships, length, start, orientation)
        if error is not None:
            raise PlacementError(error)
        ship = Ship(
            id=0,
            player_id=player.id,
            length=length,
            row=row,
            col=col,
            orientation=orientation,
            sunk=False,
        )
        return self.game_repository.save_ship(ship)

    def move_ship(
        self,
        game_id: str,
        token: str,
        ship_id: int,
        row: int,
        col: int,
        orientation: Orientation,
    ) -> Ship:
        '''Move a placed ship to a new position.

        [wingman: REQ-2 REQ-5]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        player = self.authenticate(game_id, token)
        ship = self.game_repository.find_ship(ship_id)
        if ship is None or ship.player_id != player.id:
            raise GameError('Ship not found', status_code=404)
        if player.fleet_confirmed:
            raise PlacementError('Your fleet is locked')
        if game.status != GameStatus.PLACING or game.pending_handover_player_id is not None:
            raise PlacementError('It is not your turn to place')
        ships = self.game_repository.find_ships(player.id)
        other_ships = [existing for existing in ships if existing.id != ship.id]
        orientation = self._coerce_orientation(orientation)
        start = Coordinate(row, col)
        error = self.rules.validate_placement(other_ships, ship.length, start, orientation)
        if error is not None:
            raise PlacementError(error)
        ship.row = row
        ship.col = col
        ship.orientation = orientation
        return self.game_repository.save_ship(ship)

    def auto_place_fleet(self, game_id: str, token: str) -> list[Ship]:
        '''Replace the authenticated player fleet with a generated fleet.

        [wingman: REQ-3 REQ-5 REQ-26]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        player = self.authenticate(game_id, token)
        if (
            game.status != GameStatus.PLACING
            or game.pending_handover_player_id is not None
            or game.current_player_id != player.id
        ):
            raise PlacementError('It is not your turn to place')
        if player.fleet_confirmed:
            raise PlacementError('Your fleet is locked')
        self.game_repository.delete_ships(player.id)
        generated = self.rules.generate_fleet()
        ships: list[Ship] = []
        for length, start, orientation in generated:
            ship = Ship(
                id=0,
                player_id=player.id,
                length=length,
                row=start.row,
                col=start.col,
                orientation=orientation,
                sunk=False,
            )
            ships.append(self.game_repository.save_ship(ship))
        return ships

    def confirm_fleet(self, game_id: str, token: str) -> Game:
        '''Lock the authenticated player fleet and advance the phase.

        [wingman: REQ-5 REQ-6 REQ-11 REQ-26 REQ-27]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        player = self.authenticate(game_id, token)
        if (
            game.status != GameStatus.PLACING
            or game.pending_handover_player_id is not None
            or game.current_player_id != player.id
        ):
            raise PlacementError('It is not your turn to place')
        if player.fleet_confirmed:
            raise PlacementError('Your fleet is locked')
        ships = self.game_repository.find_ships(player.id)
        error = self.rules.validate_fleet_complete(ships)
        if error is not None:
            raise PlacementError(error)
        player.fleet_confirmed = True
        self.game_repository.save_player(player)
        players = self.game_repository.find_players(game_id)
        if len(players) != 2:
            raise GameError('Game does not have two players')
        first, second = players[0], players[1]
        if player.id == first.id:
            game.current_player_id = second.id
            game.pending_handover_player_id = second.id
        else:
            game.status = GameStatus.BATTLE
            game.current_player_id = first.id
            game.pending_handover_player_id = first.id
        self.game_repository.save_game(game)
        return game

    def confirm_handover(self, game_id: str, token: str) -> Game:
        '''Clear the pending handover for the incoming player.

        [wingman: REQ-6 REQ-16 REQ-26 REQ-28]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        player = self.authenticate(game_id, token)
        if game.pending_handover_player_id is None:
            return game
        if game.pending_handover_player_id != player.id:
            raise Forbidden('Invalid player token for this game')
        game.pending_handover_player_id = None
        self.game_repository.save_game(game)
        return game

    def attack(self, game_id: str, token: str, row: int, col: int) -> Attack:
        '''Resolve an attack in the battle phase.

        [wingman: REQ-6 REQ-7 REQ-8 REQ-9 REQ-10 REQ-11 REQ-24 REQ-29]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        players = self.game_repository.find_players(game_id)
        if game.status == GameStatus.FINISHED:
            raise GameError('Game is over')
        if game.status != GameStatus.BATTLE:
            raise GameError('Game is not in battle')
        player = self.authenticate(game_id, token)
        if game.current_player_id != player.id:
            raise GameError('It is not your turn', status_code=403)
        target = Coordinate(row, col)
        if not target.is_on_board(self.rules.board_size):
            raise GameError('Cell is outside the board')
        if len(players) != 2:
            raise GameError('Game does not have two players')
        target_player = next((candidate for candidate in players if candidate.id != player.id), None)
        if target_player is None:
            raise GameError('Opponent not found')
        if self.attack_repository.exists(game_id, target_player.id, row, col):
            raise GameError('Cell already attacked')
        ships = self.game_repository.find_ships(target_player.id)
        result = self.rules.resolve_attack(ships, target)
        attack = Attack(
            id=0,
            game_id=game_id,
            attacker_id=player.id,
            target_player_id=target_player.id,
            row=row,
            col=col,
            result=result,
            created_at=datetime.now(timezone.utc),
        )
        try:
            attack = self.attack_repository.create(attack)
        except sqlite3.IntegrityError as exc:
            raise GameError('Cell already attacked') from exc
        attacks = self.attack_repository.find_by_game(game_id)
        old_sunk = {ship.id: ship.sunk for ship in ships}
        self.rules.mark_sunk_ships(ships, attacks)
        for ship in ships:
            if ship.sunk != old_sunk.get(ship.id, False):
                self.game_repository.save_ship(ship)
        if self.rules.is_fleet_destroyed(ships, attacks):
            game.status = GameStatus.FINISHED
            game.winner_id = player.id
            game.pending_handover_player_id = None
            if not self.statistics_repository.exists_for_game(game_id):
                self.statistics_repository.record_win(game_id, player.name.strip())
        else:
            next_id = self.rules.next_player_id(players, player.id)
            game.current_player_id = next_id
            game.pending_handover_player_id = next_id
        self.game_repository.save_game(game)
        return attack

    def get_public_state(self, game_id: str) -> dict:
        '''Return the token-free public game state.

        [wingman: REQ-6 REQ-13 REQ-16 REQ-18 REQ-26]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        players = self.game_repository.find_players(game_id)
        attacks = self.attack_repository.find_by_game(game_id)
        player_names = {player.id: player.name for player in players}
        sunk_ships: list[dict] = []
        for player in players:
            ships = self.game_repository.find_ships(player.id)
            for ship in self.rules.mark_sunk_ships(ships, attacks):
                sunk_ships.append(
                    {
                        'player': player.name,
                        'length': ship.length,
                        'cells': [cell.label() for cell in ship.occupied_cells()],
                    }
                )
        attack_history = [
            {
                'id': attack.id,
                'attacker': player_names.get(attack.attacker_id),
                'target': player_names.get(attack.target_player_id),
                'row': attack.row,
                'col': attack.col,
                'label': Coordinate(attack.row, attack.col).label(),
                'result': attack.result.value,
                'created_at': attack.created_at.isoformat() if attack.created_at else None,
            }
            for attack in attacks
        ]
        return {
            'game_id': game.id,
            'status': game.status.value.lower(),
            'current_player': player_names.get(game.current_player_id),
            'winner': player_names.get(game.winner_id),
            'handover_pending': game.is_handover_pending(),
            'handover_player': player_names.get(game.pending_handover_player_id),
            'players': [
                {
                    'id': player.id,
                    'name': player.name,
                    'turn_order': player.turn_order,
                    'fleet_confirmed': player.fleet_confirmed,
                }
                for player in players
            ],
            'attacks': attack_history,
            'sunk_ships': sunk_ships,
        }

    def get_own_board(self, game_id: str, token: str) -> dict:
        '''Return the authenticated player own ship positions.

        [wingman: REQ-6 REQ-14 REQ-28]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        player = self.authenticate(game_id, token)
        if game.pending_handover_player_id is not None:
            raise Forbidden('Confirm the handover before viewing your board')
        ships = self.game_repository.find_ships(player.id)
        return {
            'game_id': game.id,
            'player': player.name,
            'ships': [
                {
                    'id': ship.id,
                    'length': ship.length,
                    'row': ship.row,
                    'col': ship.col,
                    'orientation': ship.orientation.value,
                    'sunk': ship.sunk,
                    'cells': [cell.label() for cell in ship.occupied_cells()],
                }
                for ship in ships
            ],
        }

    def get_statistics(self) -> list[dict]:
        '''Return the token-free lifetime win totals.

        [wingman: REQ-31 REQ-32]
        '''
        return [
            {'name': name, 'wins': wins}
            for name, wins in self.statistics_repository.find_totals()
        ]

    def start_new_game(self, game_id: str) -> Game:
        '''Create a fresh game reusing the two player names.

        [wingman: REQ-12]
        '''
        game = self.game_repository.find_by_id(game_id)
        if game is None:
            raise NotFound('Game not found')
        players = self.game_repository.find_players(game_id)
        if len(players) != 2:
            raise GameError('Game does not have two players')
        return self.create_game(players[0].name, players[1].name)

    def authenticate(self, game_id: str, token: str) -> Player:
        '''Resolve the player owning the token for this game.

        [wingman: REQ-14 REQ-17]
        '''
        players = self.game_repository.find_players(game_id)
        for player in players:
            if player.verify_token(token):
                return player
        raise Forbidden('Invalid player token for this game')

    def _coerce_orientation(self, orientation: Orientation | str) -> Orientation:
        '''Convert a string orientation to the enum value.

        [wingman: REQ-2]
        '''
        if isinstance(orientation, Orientation):
            return orientation
        try:
            return Orientation(str(orientation).upper())
        except ValueError as exc:
            raise PlacementError('Invalid orientation') from exc
