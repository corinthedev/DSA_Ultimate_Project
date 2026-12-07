import random
from collections import deque
from typing import Final

from src.api import (
    ArtifactDefinition,
    CharacterDefinition,
    EnemyDefinition,
    GenerationFailure,
    LevelDefinition,
    LevelSpecification,
    Position,
    Terrain,
    TerrainGeneratorContract,
)


class LevelGenerationFailure(GenerationFailure):
    def __init__(self, level_component: str, reason: str, attempts: int = 0) -> None:
        if type(level_component) is not str or type(reason) is not str:
            raise TypeError("Fields for the Level Component and Reason must be a valid string value!")
        
        self._level_component: Final[str] = level_component
        self._reason: Final[str] = reason
        self._attempts: Final[int] = attempts
            
        formatted_reason: str = f"{reason} (after {attempts} attempts)" if attempts > 0 else reason
            
        super().__init__(level_component, formatted_reason)
        
    @property
    def level_component(self):
        return self._level_component
    
    @property
    def reason(self):
        return self._reason
    
    @property
    def attempts(self):
        return self._attempts

class LevelGenerator:
    def __init__(self, terrain_generator: TerrainGeneratorContract) -> None:
        self.__level_cardinal_directions: Final[dict[str, tuple[int, int]]] = {
            "N": (-1, 0),
            "E": (0, 1),
            "S": (1, 0),
            "W": (0, -1)
        }
        self._terrain_generator: Final[TerrainGeneratorContract] = terrain_generator

    def generate_level(self, specification: LevelSpecification, seed: int) -> LevelDefinition:
        if type(seed) is not int or seed < 0:
            raise ValueError("The seed must be a non-negative integer. Negative integers are not accepted.")
        
        rng = random.Random(seed)
        last_reason: str = "Unable to satisfy the required level specification!"
        
        for attempt in range(specification.max_attempts):
            attempt_seed: int = attempt + seed
            
            try:
                terrain: Terrain = self._terrain_generator.generate_terrain(
                    specification.terrain_spec,
                    attempt_seed
                )
            except GenerationFailure as exc:
                last_reason = exc.reason
                continue
            
            terrain_neighbor_map: dict[Position, tuple[Position, ...]] = self._map_traversable_terrain_neighbors(terrain)
            open_terrain_tiles: list[Position] = sorted(terrain_neighbor_map)
            
            if len(open_terrain_tiles) < 2:
                last_reason = "The generated terrain has less than 2 tiles open, which is the minimum required for a level."
                continue
            
            lv_branch_tiles: int = 0
            for tile_neighbor in terrain_neighbor_map.values():
                if len(tile_neighbor) >= 3:
                    lv_branch_tiles += 1
                    
            if lv_branch_tiles < specification.min_branch_tiles:
                last_reason = f"The terrain has {lv_branch_tiles} branch tiles, but the level expected at least {specification.min_branch_tiles}."
                continue
            
            lv_dead_end_tiles: int = 0
            for tile_neighbor in terrain_neighbor_map.values():
                if len(tile_neighbor) == 1:
                    lv_dead_end_tiles += 1
                    
            if lv_dead_end_tiles > specification.max_dead_end_tiles:
                last_reason = f"The terrain contains {lv_dead_end_tiles} dead-end tiles, but the level only allows a maximum of {specification.max_dead_end_tiles}."
                    
            terrain_endpoints: tuple[Position, Position] | None = self._choose_opposite_endpoints(
                terrain_neighbor_map,
                open_terrain_tiles,
                specification,
                attempt_seed,
                rng
            )
            if terrain_endpoints is None:
                last_reason = "There are no valid start or end pairs, whihc are needed to satisfy the route constraints."
                continue
            
            start, end = terrain_endpoints
            
            placed_level_entities: tuple[tuple[ArtifactDefinition, ...], tuple[EnemyDefinition, ...]] | None = self._place_artifacts_and_enemies(
                open_terrain_tiles,
                start,
                end,
                specification,
                rng
            )
            if placed_level_entities is None:
                last_reason = "There aren't enough open tiles to place the artifacts and enemies in the level."
                continue
            
            artifacts, enemies = placed_level_entities
            
            return LevelDefinition(
                level_id=specification.level_id,
                profile_id=specification.profile_id,
                seed=seed,
                terrain=terrain,
                start=start,
                exit=end,
                character=CharacterDefinition(specification.agent_id),
                artifacts=artifacts,
                enemies=enemies
            )
            
        raise LevelGenerationFailure(
            "LevelGenerator",
            last_reason,
            specification.max_attempts
        )
    
    def _map_traversable_terrain_neighbors(self, terrain: Terrain) -> dict[Position, tuple[Position, ...]]:
        open_tile_positions: set[Position] = set()
        
        for row in range(terrain.rows):
            for column in range(terrain.columns):
                position: Position = Position(row, column)
                if terrain.is_traversable(position):
                    open_tile_positions.add(position)
                    
        tile_neighbor_map: dict[Position, tuple[Position, ...]] = {}
        
        for position in open_tile_positions:
            tile_neighbors: list[Position] = []
            
            for delta_row, delta_column in self.__level_cardinal_directions.values():
                tile = Position(position.row + delta_row, position.column + delta_column)
                
                if tile in open_tile_positions:
                    tile_neighbors.append(tile)
                    
            tile_neighbor_map[position] = tuple(tile_neighbors)
                
        return tile_neighbor_map
        
    def _compute_shortest_path(self, tile_neighbor_map: dict[Position, tuple[Position, ...]], source: Position) -> tuple[dict[Position, int], dict[Position, Position | None]]:
        tile_distances: dict[Position, int] = { source: 0 }
        tile_parents: dict[Position, Position | None] = { source: None }
        tile_queue: deque[Position] = deque( [source] )
        
        while tile_queue:
            current_tile: Position = tile_queue.popleft()
            next_distance: int = tile_distances[current_tile] + 1
            
            for tile_neighbor in tile_neighbor_map[current_tile]:
                if tile_neighbor not in tile_distances:
                    tile_distances[tile_neighbor] = next_distance
                    tile_parents[tile_neighbor] = current_tile
                    tile_queue.append(tile_neighbor)
                    
        return tile_distances, tile_parents
    
    def _trace_path(self, tile_parents: dict[Position, Position | None], target_tile: Position) -> list[Position]:
        terrain_path: list[Position] = []
        current_tile: Position | None = target_tile
        
        while current_tile is not None:
            terrain_path.append(current_tile)
            current_tile = tile_parents[current_tile]
            
        terrain_path.reverse()
        return terrain_path
    
    def _has_second_route(self, tile_neighbor_map: dict[Position, tuple[Position, ...]], shortest_path: list[Position]) -> bool:
        start: Position =  shortest_path[0]
        target_tile: Position =  shortest_path[-1]
        
        for tile_index in range(len(shortest_path) - 1):
            point_a: Position = shortest_path[tile_index]
            point_b: Position = shortest_path[tile_index + 1]
            visited_tiles: set[Position] = { start }
            tile_queue: deque[Position] = deque([ start ])
            
            while tile_queue:
                current_tile: Position = tile_queue.popleft()
                if current_tile == target_tile:
                    return True
                
                for tile_neighbor in tile_neighbor_map[current_tile]:
                    if (
                        (current_tile == point_a and tile_neighbor == point_b)
                        or
                        (current_tile == point_b and tile_neighbor == point_a)
                    ): continue
                    
                    if tile_neighbor not in visited_tiles:
                        visited_tiles.add(tile_neighbor)
                        tile_queue.append(tile_neighbor)
            
        return False
    
    def _choose_opposite_endpoints(
        self, 
        tile_neighbor_map: dict[Position, tuple[Position, ...]], 
        open_terrain_tiles: list[Position], 
        level_spec: LevelSpecification, 
        seed: int,
        rng: random.Random
    ) -> tuple[Position, Position] | None:
        # specification variables
        min_moves: int = level_spec.min_route_moves
        max_moves: int = level_spec.max_route_moves
        max_turns: int = level_spec.max_turns
        requires_alt_path: bool = level_spec.require_alternate_path
        
        max_allowed: int = min(max_moves, max_turns)
        if min_moves > max_allowed: return None
        
        best_score: tuple[int, int] | None = None
        best_pair: list[tuple[Position, Position]] = []
        
        for start_pos in open_terrain_tiles:
            tile_distances, tile_parents = self._compute_shortest_path(tile_neighbor_map, start_pos)
            
            for end_pos in open_terrain_tiles:
                if end_pos <= start_pos or end_pos not in tile_distances: 
                    continue
                
                lv_route_moves: int = tile_distances[end_pos]
                if not (min_moves <= lv_route_moves <= max_allowed): 
                    continue
                
                lv_score: tuple[int, int] = (lv_route_moves, start_pos.manhattan_distance(end_pos))
                if best_score is not None and lv_score < best_score: 
                    continue
                
                if requires_alt_path:
                    shortest_terrain_path: list[Position] = self._trace_path(tile_parents, end_pos)
                    if not self._has_second_route(tile_neighbor_map, shortest_terrain_path):
                        continue
                    
                if best_score is None or lv_score > best_score:
                    best_score = lv_score
                    best_pair = [(start_pos, end_pos)]
                else:
                    best_pair.append((start_pos, end_pos))
                    
        if not best_pair:
            return None
        
        start_pos, end_pos = min(
            best_pair,
            key=lambda pair: (pair[0], -pair[1].row, -pair[1].column)
        )
        
        return rng.choice([(end_pos, start_pos), (start_pos, end_pos)])
        
    def _place_artifacts_and_enemies(
        self,
        open_terrain_tiles: list[Position],
        start: Position,
        end: Position,
        lv_spec: LevelSpecification,
        rng: random.Random
    ) -> tuple[tuple[ArtifactDefinition, ...], tuple[EnemyDefinition, ...]] | None:
        artifact_count: int = lv_spec.artifact_count
        enemy_count: int = lv_spec.enemy_count
        
        allow_entities_on_endpoints: bool = lv_spec.allow_entities_on_endpoints
        allow_entity_overlap: bool = lv_spec.allow_entity_overlap
        
        min_artifact_value: int = lv_spec.artifact_value_min
        max_artifact_value: int = lv_spec.artifact_value_max
        
        min_enemy_penalty: int = lv_spec.enemy_penalty_min
        max_enemy_penalty: int = lv_spec.enemy_penalty_max
        
        total_entities: int = artifact_count + enemy_count
        if total_entities == 0:
            return (), ()
        
        if allow_entities_on_endpoints:
            tile_candidates: list[Position] = list(open_terrain_tiles)
        else:
            tile_candidates: list[Position] = []
            
            for position in open_terrain_tiles:
                if position != start and position != end:
                    tile_candidates.append(position)
                    
        if allow_entity_overlap:
            if not tile_candidates:
                return None
            
            chosen_tile_position: list[Position] = rng.choices(tile_candidates, k=total_entities)
        else:
            print(f"open={len(open_terrain_tiles)}, candidates={len(tile_candidates)}, needed={total_entities}")
            if len(tile_candidates) < total_entities:
                return None
            
            chosen_tile_position: list[Position] = rng.sample(tile_candidates, k=total_entities)
        
        artifact_positions: list[Position] = chosen_tile_position[:artifact_count]
        enemy_positions: list[Position] = chosen_tile_position[artifact_count:]
        lv_artifacts: tuple[ArtifactDefinition, ...] = tuple(
            ArtifactDefinition(
                artifact_id=f"artifact-{artifact_index + 1}",
                position=artifact_pos,
                value=rng.randint(  min_artifact_value, max_artifact_value)
            )
            
            for artifact_index, artifact_pos in enumerate(artifact_positions)
        )
        lv_enemies: tuple[EnemyDefinition, ...] = tuple(
            EnemyDefinition(
                enemy_id=f"enemy-{enemy_index + 1}",
                position=enemy_pos,
                encounter_penalty=rng.randint(min_enemy_penalty, max_enemy_penalty)
            )
            
            for enemy_index, enemy_pos in enumerate(enemy_positions)
        )
        
        return lv_artifacts, lv_enemies