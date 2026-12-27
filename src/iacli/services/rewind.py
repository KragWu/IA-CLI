"""Journal des fichiers modifiés par tour, pour les restaurer (ADR 0029)."""

from iacli.domain.rewind import CheckpointError, FileChange, RestorePlan, plan_restore
from iacli.services.ports import WorkspaceCheckpoints


class CheckpointJournal:
    """Capture le projet avant la première écriture ou commande d'un tour, puis à la fin
    du tour. Un tour qui n'écrit rien ne coûte rien."""

    def __init__(self, checkpoints: WorkspaceCheckpoints) -> None:
        self._checkpoints = checkpoints
        self._changes: list[tuple[int, list[FileChange]]] = []
        self._turn = 0
        self._before: str | None = None
        self._failed = False
        # Les changements des tours 1 à `_floor` sont inconnus : pas de retour avant.
        self._floor = 0

    def begin_turn(self, turn: int) -> None:
        self._turn = turn
        self._before = None
        self._failed = False

    def before_write(self) -> None:
        """`CheckpointError` (une fois par tour) si la capture échoue."""
        if self._before is not None or self._failed:
            return
        try:
            self._before = self._checkpoints.capture()
        except CheckpointError:
            self._lose_turn()
            raise

    def end_turn(self) -> None:
        if self._before is None or self._failed:
            return
        try:
            after = self._checkpoints.capture()
            changes = self._checkpoints.changes(self._before, after)
        except CheckpointError:
            self._lose_turn()
            raise
        if changes:
            self._changes.append((self._turn, changes))

    def _lose_turn(self) -> None:
        self._failed = True
        self._floor = max(self._floor, self._turn)

    def has_changes(self, turn: int) -> bool:
        """Des fichiers ont été modifiés après le tour `turn`."""
        return any(number > turn for number, _ in self._changes)

    def can_restore(self, turn: int) -> bool:
        return turn >= self._floor

    def plan(self, turn: int) -> tuple[RestorePlan, str]:
        """Restauration qui ramène au tour `turn`, et son diff."""
        changes = [c for number, step in self._changes if number > turn for c in step]
        if not changes:
            return RestorePlan({}, []), ""
        current = self._checkpoints.capture()
        states = self._checkpoints.states(current, [c.path for c in changes])
        plan = plan_restore(changes, states)
        diff = self._checkpoints.diff(current, plan.targets) if plan.targets else ""
        return plan, diff

    def restore(self, turn: int, plan: RestorePlan) -> list[str]:
        """Applique `plan` et renvoie les fichiers non restaurés ; le journal n'oublie les
        tours annulés que si tout a réussi."""
        failed = self._checkpoints.restore(plan.targets)
        if not failed:
            self._changes = [step for step in self._changes if step[0] <= turn]
        return failed

    def reset(self, floor: int = 0) -> None:
        """Nouvel historique (`/clear`, `/resume`) : les points de restauration partent."""
        self._changes = []
        self._before = None
        self._floor = floor
        self._checkpoints.close()
