import random
from typing import Final

from src.api import GenerationFailure, Terrain, TerrainGenerationSpec, TerrainTopology


class TerrainGenerationFailure(GenerationFailure):
    def __init__(self, terrain_component: str, reason: str, attempts: int = 0) -> None:
        if type(terrain_component) is not str or type(reason) is not str:
            raise TypeError("Fields for the Terrain Component and Reason must be a valid string value!")
        
        self._terrain_component: Final[str] = terrain_component
        self._reason: Final[str] = reason
        self._attempts: Final[int] = attempts
            
        formatted_reason: str = f"{reason} (after {attempts} attempts)" if attempts > 0 else reason
            
        super().__init__(terrain_component, formatted_reason)
        
    @property
    def terrain_component(self):
        return self._terrain_component
    
    @property
    def reason(self):
        return self._reason
    
    @property
    def attempts(self):
        return self._attempts

class TerrainGenerator:
    def __init__(self) -> None:
        self.__terrain_cardinal_directions: Final[dict[str, tuple[int, int]]] = {
            "N": (-1, 0),
            "E": (0, 1),
            "S": (1, 0),
            "W": (0, -1)
        }

    def generate_terrain(self, specification: TerrainGenerationSpec, seed: int) -> Terrain:
        try:
            return self.__build_game_terrain(specification, seed)
        except TerrainGenerationFailure as gen_error:
            raise TerrainGenerationFailure(gen_error.terrain_component, gen_error.reason) from gen_error
    
    def _generate_terrain_topology_type(self, rng: random.Random, terrain_topology: TerrainTopology, rows: int, columns: int, min_open_tiles: int, max_open_tiles: int, max_attempts: int, seed: int) -> tuple[str, ...]:
        match(terrain_topology):
            case TerrainTopology.STRAIGHT_PATH:
                low: int = max(min_open_tiles, 2)
                high: int = min(max_open_tiles, max(rows, columns))
                
                if low > high:
                    raise TerrainGenerationFailure(
                        "InvalidStraightPathLength",
                        f"No straight path with {min_open_tiles} to {max_open_tiles} open tiles fits in a {rows}x{columns} terrain grid.",
                        max_attempts
                    )
                        
                for _ in range(max_attempts):
                    open_tiles: int = rng.randint(low, high)
                    terrain_path: list[list[str]] = [["#"] * columns for _ in range(rows)]
                    
                    if open_tiles <= columns:
                        for column in range(open_tiles):
                            terrain_path[0][column] = "."
                    else:
                        for row in range(open_tiles):
                            terrain_path[row][0] = "."
                            
                    return tuple("".join(terrain_line) for terrain_line in terrain_path)
                
                raise TerrainGenerationFailure(
                    "StraightPathAttemptsExhausted",
                    f"Attempts to try and generate a straight path within {max_attempts} attempts have failed.",
                    max_attempts
                )
            case TerrainTopology.BENT_PATH:
                directions: list[tuple[int, int]] = list(self.__terrain_cardinal_directions.values())

                for _ in range(max_attempts):
                    open_tiles: int = rng.randint(min_open_tiles, max_open_tiles)
                    if open_tiles < 3 or open_tiles > rows * columns:
                        continue

                    if seed % 2 == 1:
                        step_count: int = open_tiles - 1
                        east_length: int = min(columns - 1, step_count - 1)
                        south_length: int = step_count - east_length

                        if 1 <= east_length <= columns - 1 and 1 <= south_length <= rows - 1:
                            l_grid: list[list[str]] = [["#"] * columns for _ in range(rows)]
                            for column in range(east_length + 1):
                                l_grid[0][column] = "."
                            for row in range(1, south_length + 1):
                                l_grid[row][east_length] = "."
                            return tuple("".join(line) for line in l_grid)

                    path: list[tuple[int, int]] = [(0, 0)]
                    visited: set[tuple[int, int]] = {(0, 0)}
                    first_dirs: list[tuple[int, int]] = list(directions)
                    rng.shuffle(first_dirs)
                    stack: list[list[tuple[int, int]]] = [first_dirs]

                    steps_budget: int = 500
                    found: bool = False

                    while stack and steps_budget > 0:
                        steps_budget -= 1

                        if not stack[-1]:
                            stack.pop()
                            removed_tile: tuple[int, int] = path.pop()
                            visited.remove(removed_tile)
                            continue

                        dr, dc = stack[-1].pop()
                        cur_r, cur_c = path[-1]
                        nr, nc = cur_r + dr, cur_c + dc

                        if not (0 <= nr < rows and 0 <= nc < columns) or (nr, nc) in visited:
                            continue

                        touches_earlier: bool = False
                        for ar, ac in directions:
                            adj: tuple[int, int] = (nr + ar, nc + ac)
                            if adj in visited and adj != (cur_r, cur_c):
                                touches_earlier = True
                                break

                        if touches_earlier:
                            continue

                        path.append((nr, nc))
                        visited.add((nr, nc))

                        if len(path) == open_tiles:
                            turn_count: int = 0
                            for idx in range(1, len(path) - 1):
                                prev_dir = (path[idx][0] - path[idx - 1][0], path[idx][1] - path[idx - 1][1])
                                next_dir = (path[idx + 1][0] - path[idx][0], path[idx + 1][1] - path[idx][1])
                                if prev_dir != next_dir:
                                    turn_count += 1

                            target_turns: int = (
                                2 if (open_tiles >= 5 and rows >= 3 and columns >= 3 and steps_budget > 150) else 1
                            )
                            if turn_count >= target_turns:
                                found = True
                                break

                            path.pop()
                            visited.remove((nr, nc))
                            continue

                        next_dirs: list[tuple[int, int]] = list(directions)
                        rng.shuffle(next_dirs)
                        stack.append(next_dirs)

                    if found:
                        winding_grid: list[list[str]] = [["#"] * columns for _ in range(rows)]
                        for r, c in path:
                            winding_grid[r][c] = "."
                        return tuple("".join(line) for line in winding_grid)

                raise TerrainGenerationFailure(
                    "BentPathAttemptsExhausted",
                    f"Attempts to try and generate a bent path within {max_attempts} attempts have failed.",
                    max_attempts,
                )
            case TerrainTopology.BRANCHING_TREE:
                trunk_row: int = (rows - 1) // 2

                for _ in range(max_attempts):
                    open_tiles: int = rng.randint(min_open_tiles, max_open_tiles)

                    left_tiles: int = open_tiles - columns
                    spine_tiles: int = min(left_tiles, rows - 1)
                    tail_length: int = left_tiles - spine_tiles

                    if spine_tiles < 1 or tail_length > columns - 1:
                        continue

                    if tail_length > 0 and rows - 1 < trunk_row + 2:
                        continue

                    spine_column: int = min(columns // 2, columns - 1 - tail_length)

                    spine_rows: list[int] = sorted(
                        (row for row in range(rows) if row != trunk_row),
                        key=lambda row: (abs(row - trunk_row), row),
                    )[:spine_tiles]

                    terrain_path: list[list[str]] = [["#"] * columns for _ in range(rows)]

                    for column in range(columns):
                        terrain_path[trunk_row][column] = "."

                    for row in spine_rows:
                        terrain_path[row][spine_column] = "."

                    for column in range(spine_column + 1, spine_column + 1 + tail_length):
                        terrain_path[rows - 1][column] = "."

                    return tuple("".join(line) for line in terrain_path)

                raise TerrainGenerationFailure(
                    "BranchingTreeAttemptsExhausted",
                    f"Attempts to try and generate a branching tree path within {max_attempts} attempts have failed.",
                    max_attempts
                )
            case TerrainTopology.GENERAL:
                cardinal_directions: list[tuple[int, int]] = list(self.__terrain_cardinal_directions.values())
                
                for _ in range(max_attempts):
                    open_tiles: int = rng.randint(min_open_tiles, max_open_tiles)
                    terrain_region: set[tuple[int, int]] = set()
                    
                    largest_ring_tiles: int = 0
                    largest_rings: list[tuple[int, int]] = []
                    
                    for ring_height in range(3, rows + 1):
                        for ring_width in range(3, columns + 1):
                            ring_tiles: int = 2 * (ring_height + ring_width) - 4

                            if ring_tiles > open_tiles or ring_tiles < largest_ring_tiles:
                                continue

                            if ring_tiles > largest_ring_tiles:
                                largest_ring_tiles = ring_tiles
                                largest_rings = []

                            largest_rings.append((ring_height, ring_width))

                    leftover_tiles: int = open_tiles - largest_ring_tiles
                    walls_needed: int = rows * columns - open_tiles
                    interior_count: int = max(rows - 2, 0) * max(columns - 2, 0)

                    if largest_rings and leftover_tiles * 4 <= largest_ring_tiles:
                        ring_height, ring_width = rng.choice(largest_rings)
                        top: int = rng.randint(0, rows - ring_height)
                        left: int = rng.randint(0, columns - ring_width)

                        for row in range(top, top + ring_height):
                            for column in range(left, left + ring_width):
                                on_edge: bool = row in (top, top + ring_height - 1) or column in (left, left + ring_width - 1)

                                if on_edge:
                                    terrain_region.add((row, column))

                    elif walls_needed <= interior_count:
                        for row in range(rows):
                            for column in range(columns):
                                terrain_region.add((row, column))

                        if max_open_tiles >= rows * columns:
                            open_tiles = rows * columns
                        else:
                            wall_candidates: list[tuple[int, int]] = []

                            for row in range(1, rows - 1):
                                for column in range(1, columns - 1):
                                    wall_candidates.append((row, column))

                            while len(terrain_region) > open_tiles and wall_candidates:
                                next_to_wall: list[tuple[int, int]] = []

                                for candidate in wall_candidates:
                                    for delta_row, delta_column in cardinal_directions:
                                        if (candidate[0] + delta_row, candidate[1] + delta_column) not in terrain_region:
                                            next_to_wall.append(candidate)
                                            break

                                if next_to_wall and rng.random() < 0.75:
                                    wall_tile = rng.choice(next_to_wall)
                                else:
                                    wall_tile = rng.choice(wall_candidates)

                                wall_candidates.remove(wall_tile)
                                region_without_wall: set[tuple[int, int]] = terrain_region - {wall_tile}

                                connected_tiles: set[tuple[int, int]] = {(0, 0)}
                                tiles_to_check: list[tuple[int, int]] = [(0, 0)]

                                while tiles_to_check:
                                    current_row, current_column = tiles_to_check.pop()

                                    for delta_row, delta_column in cardinal_directions:
                                        neighbour = (current_row + delta_row, current_column + delta_column)

                                        if neighbour in region_without_wall and neighbour not in connected_tiles:
                                            connected_tiles.add(neighbour)
                                            tiles_to_check.append(neighbour)

                                if len(connected_tiles) == len(region_without_wall):
                                    terrain_region = region_without_wall

                    else:
                        for column in range(min(open_tiles, columns)):
                            terrain_region.add((rows - 1, column))

                        for row in range(rows - 2, -1, -1):
                            if len(terrain_region) >= open_tiles:
                                break

                            terrain_region.add((row, 0))

                    while len(terrain_region) < open_tiles:
                        touch_counts: dict[tuple[int, int], int] = {}

                        for row, column in terrain_region:
                            for delta_row, delta_column in cardinal_directions:
                                neighbour = (row + delta_row, column + delta_column)

                                if not (0 <= neighbour[0] < rows and 0 <= neighbour[1] < columns) or neighbour in terrain_region:
                                    continue

                                touch_counts[neighbour] = touch_counts.get(neighbour, 0) + 1

                        if not touch_counts:
                            break

                        tail_tiles: list[tuple[int, int]] = [
                            neighbour for neighbour, count in touch_counts.items() if count == 1
                        ]
                        new_tile = rng.choice(sorted(tail_tiles) if tail_tiles else sorted(touch_counts))
                        terrain_region.add(new_tile)

                    if len(terrain_region) != open_tiles:
                        continue

                    terrain_rows: list[str] = []

                    for row in range(rows):
                        line: str = ""

                        for column in range(columns):
                            line += "." if (row, column) in terrain_region else "#"

                        terrain_rows.append(line)

                    return tuple(terrain_rows)

                raise TerrainGenerationFailure(
                    "GeneralTerrainAttemptsExhausted",
                    f"Attempts to try and generate a general path within {max_attempts} attempts have failed.",
                    max_attempts,
                )
            
    def __build_game_terrain(self, specification: TerrainGenerationSpec, seed: int) -> Terrain:
        rows: int = specification.rows
        columns: int = specification.columns
        min_open: int = specification.min_open_tiles
        max_open: int = specification.max_open_tiles
        attempts: int = specification.max_attempts
        topology: TerrainTopology = specification.topology
        
        rng = random.Random(seed)
        
        generated_terrain: tuple[str, ...] = self._generate_terrain_topology_type(
            rng=rng, 
            terrain_topology=topology, 
            rows=rows, 
            columns=columns,
            min_open_tiles=min_open, 
            max_open_tiles=max_open, 
            max_attempts=attempts,
            seed=seed
        )

        if tuple(len(terrain_line) for terrain_line in generated_terrain) != (columns, ) * rows:
            raise TerrainGenerationFailure(
                "InvalidTerrainSize",
                f"The generated terrain size is invalid. What was expected was {rows} rows and {columns} columns."
            )
            
        open_terrain_tiles: set[tuple[int, int]] = set()
        
        for row, row_tiles in enumerate(generated_terrain):
            for column, tile in enumerate(row_tiles):
                if tile == ".":
                    open_terrain_tiles.add((row, column))

        if not (min_open <= len(open_terrain_tiles) <= max_open):
            raise TerrainGenerationFailure(
                "InvalidOpenTileCount",
                f"Amount of open tiles is not valid. Expected {min_open} to {max_open} open tiles.",
            )
            
        tile_neighbors: dict[tuple[int, int], int] = {}
        
        for row, column in open_terrain_tiles:
            open_tile_neighbors: int = 0

            for delta_row, delta_column in self.__terrain_cardinal_directions.values():
                if (row + delta_row, column + delta_column) in open_terrain_tiles:
                    open_tile_neighbors += 1

            tile_neighbors[(row, column)] = open_tile_neighbors
        
        terrain_edges: int = sum(tile_neighbors.values()) // 2
        
        if open_terrain_tiles:
            first_tile: tuple[int, int] = next(iter(open_terrain_tiles))
            seen_tile: set[tuple[int, int]] = {first_tile}
            tile_stack: list[tuple[int, int]] = [first_tile]

            while tile_stack:
                row, column = tile_stack.pop()

                for delta_row, delta_column in self.__terrain_cardinal_directions.values():
                    tile_neighbor: tuple[int, int] = (row + delta_row, column + delta_column)

                    if tile_neighbor in open_terrain_tiles and tile_neighbor not in seen_tile:
                        seen_tile.add(tile_neighbor)
                        tile_stack.append(tile_neighbor)

            if len(seen_tile) != len(open_terrain_tiles):
                raise TerrainGenerationFailure(
                    "DisconnectedTerrain",
                    f"The only reachable tiles are {len(seen_tile)} of {len(open_terrain_tiles)} open tiles. The terrain is disconnected!",
                )
                
        most_tile_neighbors: int = max(tile_neighbors.values(), default=0)
        
        match (topology):
            case TerrainTopology.STRAIGHT_PATH:
                if (
                    len({row for row, _ in open_terrain_tiles}) > 1
                    and len({column for _, column in open_terrain_tiles}) > 1
                ):
                    raise TerrainGenerationFailure(
                        "InvalidStraightPath",
                        "Tiles that are open never lie on a single row or column",
                    )
            case TerrainTopology.BENT_PATH:
                path_bends: int = 0

                for row, column in open_terrain_tiles:
                    has_horizontal = (row, column - 1) in open_terrain_tiles or (row, column + 1) in open_terrain_tiles
                    has_vertical = (row - 1, column) in open_terrain_tiles or (row + 1, column) in open_terrain_tiles
                    if has_horizontal and has_vertical:
                        path_bends += 1

                if most_tile_neighbors > 2 or terrain_edges != len(open_terrain_tiles) - 1:
                    raise TerrainGenerationFailure(
                        "InvalidBentPath",
                        "The current amount of open tiles only form a single line without any branches or loops.",
                    )

                if path_bends < 1:
                    raise TerrainGenerationFailure(
                        "InvalidBentPath",
                        "The current terrain's path does not form a bent path.",
                    )
                        
            case TerrainTopology.BRANCHING_TREE:
                if terrain_edges != len(open_terrain_tiles) - 1:
                    raise TerrainGenerationFailure(
                        "InvalidBranchingTree",
                        "The amount of open tiles form a loop, not a branching tree.",
                    )

                if most_tile_neighbors < 3:
                    raise TerrainGenerationFailure(
                        "InvalidBranchingTree",
                        "The generated branching tree path has no tile where the branch splits.",
                    )
            
        return Terrain(generated_terrain)