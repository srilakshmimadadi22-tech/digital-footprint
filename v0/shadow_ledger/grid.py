"""The player's deduction grid.

The grid has three sub-grids, like a classic logic puzzle:

    SW -- suspects (rows) x weapons (columns)
    SP -- suspects (rows) x places  (columns)
    PW -- places   (rows) x weapons (columns)

Each cell is EMPTY, CROSS ("not this") or TICK ("this one").
"""

from typing import Dict, List

EMPTY, CROSS, TICK = 0, 1, 2
SYMBOLS = {EMPTY: ".", CROSS: "x", TICK: "V"}
SUBGRIDS = ("SW", "SP", "PW")


class DeductionGrid:
    """A square n x n deduction grid with three sub-grids."""

    def __init__(self, size: int):
        """Create an empty grid for a case with ``size`` suspects."""
        self.size = size
        self.cells: Dict[str, List[List[int]]] = {
            key: [[EMPTY] * size for _ in range(size)] for key in SUBGRIDS
        }

    def get(self, subgrid: str, row: int, col: int) -> int:
        """Return the value of one cell."""
        self._check(subgrid, row, col)
        return self.cells[subgrid][row][col]

    def set(self, subgrid: str, row: int, col: int, value: int,
            auto_cross: bool = True) -> None:
        """Set one cell.

        When a TICK is placed and ``auto_cross`` is True, every other
        empty cell in the same row and column becomes a CROSS, because
        only one item can match. When a TICK is taken away, those crosses
        are taken away again, unless another TICK still explains them.
        """
        self._check(subgrid, row, col)
        if value not in SYMBOLS:
            raise ValueError(f"Invalid cell value: {value}")
        grid = self.cells[subgrid]
        old = grid[row][col]
        grid[row][col] = value
        if value == TICK and auto_cross:
            for i in range(self.size):
                if i != col and grid[row][i] == EMPTY:
                    grid[row][i] = CROSS
                if i != row and grid[i][col] == EMPTY:
                    grid[i][col] = CROSS
        elif old == TICK and auto_cross:
            for r, c in ([(row, i) for i in range(self.size) if i != col]
                         + [(i, col) for i in range(self.size) if i != row]):
                if grid[r][c] == CROSS and not self._has_tick(grid, r, c):
                    grid[r][c] = EMPTY

    def _has_tick(self, grid: List[List[int]], row: int, col: int) -> bool:
        """True if another cell in this row or column holds a TICK."""
        return (any(grid[row][i] == TICK for i in range(self.size))
                or any(grid[i][col] == TICK for i in range(self.size)))

    def cycle(self, subgrid: str, row: int, col: int,
              auto_cross: bool = True) -> int:
        """Move a cell to its next value (empty -> cross -> tick -> empty)
        and return the new value."""
        value = (self.get(subgrid, row, col) + 1) % 3
        self.set(subgrid, row, col, value, auto_cross)
        return value

    def clear(self) -> None:
        """Reset every cell to EMPTY."""
        for key in SUBGRIDS:
            self.cells[key] = [[EMPTY] * self.size for _ in range(self.size)]

    def to_dict(self) -> Dict[str, List[List[int]]]:
        """Return the grid as plain lists, ready to be saved as JSON."""
        return {key: [row[:] for row in rows]
                for key, rows in self.cells.items()}

    @classmethod
    def from_dict(cls, data: Dict[str, List[List[int]]]) -> "DeductionGrid":
        """Rebuild a grid from :meth:`to_dict` output."""
        size = len(data["SW"])
        grid = cls(size)
        for key in SUBGRIDS:
            grid.cells[key] = [list(row) for row in data[key]]
        return grid

    def _check(self, subgrid: str, row: int, col: int) -> None:
        """Raise a clear error for an invalid sub-grid or position."""
        if subgrid not in SUBGRIDS:
            raise ValueError(f"Sub-grid must be one of {SUBGRIDS}")
        if not (0 <= row < self.size and 0 <= col < self.size):
            raise IndexError(f"Cell ({row}, {col}) is outside the grid")
