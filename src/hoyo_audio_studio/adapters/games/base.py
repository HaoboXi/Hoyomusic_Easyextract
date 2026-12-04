from pathlib import Path
from typing import Protocol


class GameAdapter(Protocol):
    game_id: str

    def validate(self, root: Path) -> str:
        """Return import kind for an existing extracted project."""
        ...

