"""One bit per legal role assignment, independent of player observations."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from types import MappingProxyType

from .roles import Role, _roster


# Each branch stores its number of leaves, the next seat's role and its children.
_Branches = tuple[tuple[int, Role, "_Branches"], ...]
_Masks = dict[tuple[int, Role], int]


@dataclass(frozen=True, slots=True, repr=False, eq=False)
class RosterIndex:
    all: int
    spy: int
    _masks: Mapping[tuple[int, Role], int]
    _branches: _Branches

    def mask(self, seat: int, role: Role) -> int:
        """Worlds in which this seat holds the given role."""
        if type(seat) is not int or not 0 <= seat < 10 or not isinstance(role, Role):
            raise ValueError("expected a seat from 0 to 9 and a Role")
        return self._masks.get((seat, role), 0)

    def roster(self, bit_index: int) -> tuple[Role, ...]:
        """Recover an assignment by following subtree sizes from the root."""
        if type(bit_index) is not int or not 0 <= bit_index < self.all.bit_length():
            raise ValueError("roster index out of range")
        roles = []
        branches = self._branches
        while branches:
            for width, role, children in branches:
                if bit_index < width:
                    roles.append(role)
                    branches = children
                    break
                bit_index -= width
        return tuple(roles)


@cache
def index(variant: str) -> RosterIndex:
    """Build the masks once per variant, sharing identical suffixes while building."""

    @cache
    def suffix(cards: tuple[Role, ...]) -> tuple[int, _Masks, _Branches]:
        if not cards:
            return 1, {}, ()
        seat = 10 - len(cards)
        offset = 0
        masks: _Masks = {}
        branches = []
        for i, role in enumerate(cards):
            # Sorted cards give indistinguishable copies just one branch.
            if (i and role is cards[i - 1]) or (seat == 0 and role is Role.WOLF):
                continue
            width, child_masks, children = suffix(cards[:i] + cards[i + 1:])
            branches.append((width, role, children))
            # Consecutive leaves in this block have the same role in this seat.
            masks[seat, role] = ((1 << width) - 1) << offset
            for key, bits in child_masks.items():
                masks[key] = masks.get(key, 0) | (bits << offset)
            offset += width
        return offset, masks, tuple(branches)

    size, masks, branches = suffix(tuple(sorted(_roster(variant, False))))
    spy = 0
    if variant == "F":
        # Append a second block, keeping the spy prior separate from the index.
        width, extra, children = suffix(tuple(sorted(_roster(variant, True))))
        for key, bits in extra.items():
            masks[key] = masks.get(key, 0) | (bits << size)
        branches += children
        spy = ((1 << width) - 1) << size
        size += width
    suffix.cache_clear()
    return RosterIndex((1 << size) - 1, spy, MappingProxyType(masks), branches)
