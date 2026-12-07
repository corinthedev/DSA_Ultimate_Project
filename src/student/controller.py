import heapq
from typing import Final

from src.api import (
    ArtifactDefinition,
    Position,
    WorldAction,
    WorldActionType,
    WorldSnapshot,
)


class AgentController:
    def __init__(self) -> None:
        self.__movement_deltas: Final[tuple[tuple[WorldActionType, int, int], ...]] = (
            (WorldActionType.MOVE_NORTH, -1, 0),
            (WorldActionType.MOVE_SOUTH, 1, 0),
            (WorldActionType.MOVE_WEST, 0, -1),
            (WorldActionType.MOVE_EAST, 0, 1),
            (WorldActionType.WAIT, 0, 0),
        )

    def choose_action(self, state: WorldSnapshot, agent_id: str) -> WorldAction:
       return self._agent_movement(state)

    def _enemy_patrol(self, state: WorldSnapshot, enemy_turn_offset: int = 1) -> dict[str, Position]:
        defeated_enemies: set[str] = set(state.defeated_enemy_ids)
        observed_phases: dict[str, Position] = {}

        for enemy in state.enemy_observations:
            if enemy.phase is not None:
                observed_phases[enemy.enemy_id] = enemy.phase

        enemy_patrol_positions: dict[str, Position] = {}

        for enemy_patrol in state.level.patrols:
            if enemy_patrol.enemy_id in defeated_enemies:
                continue

            current_enemy_phase: int = observed_phases.get(
                enemy_patrol.enemy_id, 
                (enemy_patrol.initial_phase + state.turn) % enemy_patrol.period
            )
            next_enemy_phase = (current_enemy_phase + enemy_turn_offset) % enemy_patrol.period
            enemy_patrol_positions[enemy_patrol.enemy_id] = enemy_patrol.positions[next_enemy_phase]

        return enemy_patrol_positions

    def _enemy_movement(self, state: WorldSnapshot, enemy_turn_offset: int = 1) -> dict[Position, int]:
        defeated_enemies: set[str] = set(state.defeated_enemy_ids)
        enemy_patrol_positions: dict[str, Position] = self._enemy_patrol(state, enemy_turn_offset)
        observed_enemy_positions: dict[str, Position] = {}

        for enemy in state.enemy_observations:
            if enemy.position is not None:
                observed_enemy_positions[enemy.enemy_id] = enemy.position

        terrain_tile_penalties  : dict[Position, int] = {}

        for enemy in state.level.enemies:
            if enemy.enemy_id in defeated_enemies:
                continue

            enemy_position: Position = enemy_patrol_positions.get(
                enemy.enemy_id, 
                observed_enemy_positions.get(enemy.enemy_id, enemy.position)
            )
            terrain_tile_penalties[enemy_position] = terrain_tile_penalties.get(enemy_position, 0) + enemy.encounter_penalty

        return terrain_tile_penalties

    def _agent_movement(self, state: WorldSnapshot) -> WorldAction:
        allowed_actions: set[WorldActionType] = set(state.allowed_actions)
        position: Position = state.agent_position
        exit_position: Position = state.exit_position

        if state.deadline_turn is not None:
            turns_limit: int = state.deadline_turn
        else:
            turns_limit = state.max_turns

        remaining_turns: int = max(1, turns_limit - state.turn)

        if WorldActionType.COLLECT in allowed_actions:
            next_turn_patrols: set[Position] = set(self._enemy_patrol(state, 1).values())

            if position not in next_turn_patrols:
                collected_artifacts: set[str] = set(state.collected_artifact_ids)
                
                for artifact in state.level.artifacts:
                    if artifact.artifact_id not in collected_artifacts and artifact.position == position:
                        return WorldAction(WorldActionType.COLLECT, target_id=artifact.artifact_id)

        objective_position: Position = exit_position
        step_cost: int = max(1, state.deduction_rate)

        if WorldActionType.COLLECT in allowed_actions:
            collected_artifacts: set[str] = set(state.collected_artifact_ids)
            direct_exit_distance: int = position.manhattan_distance(exit_position)
            best_gain: int = 0
            best_artifact: ArtifactDefinition | None = None

            patrol_ids: set[str] = {p.enemy_id for p in state.level.patrols}
            defeated_enemies: set[str] = set(state.defeated_enemy_ids)
            static_penalties: dict[Position, int] = {
                e.position: e.encounter_penalty + step_cost
                for e in state.level.enemies
                if e.enemy_id not in defeated_enemies and e.enemy_id not in patrol_ids
            }

            for artifact in state.level.artifacts:
                if artifact.artifact_id in collected_artifacts:
                    continue

                total_steps: int = (
                    position.manhattan_distance(artifact.position)
                    + artifact.position.manhattan_distance(exit_position)
                    + 2
                )
                if total_steps > remaining_turns:
                    continue

                extra_steps: int = (total_steps - 1) - direct_exit_distance
                enemy_cost: int = static_penalties.get(artifact.position, 0)
                net_gain: int = artifact.value - (extra_steps * step_cost) - enemy_cost

                if net_gain > best_gain:
                    best_gain = net_gain
                    best_artifact = artifact

            if best_artifact is not None:
                objective_position = best_artifact.position

        if position == exit_position and objective_position == exit_position and WorldActionType.EXIT in allowed_actions:
            return WorldAction(WorldActionType.EXIT)

        terrain_moves: list[tuple[WorldActionType, int, int]] = []
        for action_type, delta_row, delta_column in self.__movement_deltas:
            if action_type in allowed_actions:
                terrain_moves.append((action_type, delta_row, delta_column))

        patrol_ids: set[str] = {p.enemy_id for p in state.level.patrols}
        defeated_enemies: set[str] = set(state.defeated_enemy_ids)
        static_enemies: dict[Position, str] = {
            enemy.position: enemy.enemy_id
            for enemy in state.level.enemies
            if enemy.enemy_id not in defeated_enemies and enemy.enemy_id not in patrol_ids
        }
        can_engage: bool = WorldActionType.ENGAGE in allowed_actions

        step_cost: int = max(1, state.deduction_rate)
        enemy_cache: dict[int, dict[Position, int]] = {}
        patrol_cache: dict[int, set[Position]] = {}
        max_search_steps: int = min(remaining_turns, state.rows * state.columns * 2)

        frontier: list[tuple[int, int, int, int, WorldActionType | None]] = [
            (0, 0, position.row, position.column, None)
        ]
        best_cost: dict[tuple[Position, int], int] = {(position, 0): 0}

        while frontier:
            cost, steps, row, col, first_action = heapq.heappop(frontier)
            current_position = Position(row, col)

            if cost > best_cost.get((current_position, steps), 10**9):
                continue

            if current_position == objective_position and first_action is not None:
                for act, dr, dc in terrain_moves:
                    if act == first_action:
                        immediate_next = Position(position.row + dr, position.column + dc)
                        if immediate_next in static_enemies and can_engage:
                            return WorldAction(WorldActionType.ENGAGE, target_id=static_enemies[immediate_next])
                        break
                return WorldAction(first_action)

            if steps >= max_search_steps:
                continue

            next_step: int = steps + 1
            for t in (steps, next_step):
                if t not in enemy_cache:
                    enemy_cache[t] = self._enemy_movement(state, t)
                if t not in patrol_cache:
                    patrol_cache[t] = set(self._enemy_patrol(state, t).values())

            next_enemies: dict[Position, int] = enemy_cache[next_step]
            current_patrols: set[Position] = patrol_cache[steps]
            next_patrols: set[Position] = patrol_cache[next_step]

            for action_type, delta_row, delta_column in terrain_moves:
                next_position = Position(row + delta_row, col + delta_column)
                if not state.is_traversable(next_position):
                    continue

                if next_position in static_enemies:
                    if not can_engage or steps + 2 > max_search_steps:
                        continue
                    if current_position in next_patrols:
                        continue
                    step_after: int = steps + 2
                    if step_after not in patrol_cache:
                        patrol_cache[step_after] = set(self._enemy_patrol(state, step_after).values())
                    if next_position in next_patrols or next_position in patrol_cache[step_after]:
                        continue
                    move_step: int = step_after
                    next_cost: int = cost + (2 * step_cost) + next_enemies.get(next_position, 0)
                else:
                    if next_position in current_patrols or next_position in next_patrols:
                        continue
                    move_step = next_step
                    next_cost = cost + step_cost + next_enemies.get(next_position, 0)

                if next_cost < best_cost.get((next_position, move_step), 10**9):
                    best_cost[(next_position, move_step)] = next_cost
                    starting_move: WorldActionType = first_action if first_action is not None else action_type
                    heapq.heappush(
                        frontier,
                        (next_cost, move_step, next_position.row, next_position.column, starting_move),
                    )

        if position == exit_position and WorldActionType.EXIT in allowed_actions:
            return WorldAction(WorldActionType.EXIT)
        
        if WorldActionType.WAIT in allowed_actions:
            return WorldAction.wait()

        for action_type, delta_row, delta_column in terrain_moves:
            if state.is_traversable(Position(position.row + delta_row, position.column + delta_column)):
                return WorldAction(action_type)

        return WorldAction(state.allowed_actions[0])