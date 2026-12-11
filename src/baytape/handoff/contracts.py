from enum import Enum


class DeskError(ValueError):
    """Handoff request cannot be completed."""


class Missing(DeskError):
    """The specified tape, preview or receipt does not exist."""


class Conflict(DeskError):
    """The request conflicts with an existing desk record."""


class Kind(str, Enum):
    TAPE = 'tape'
    DRAFT = 'draft'
    ISSUED = 'issued'
