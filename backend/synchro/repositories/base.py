"""BaseRepository[T]: the generic data-access operations every entity repository shares."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from synchro.domain.entities import Base
from synchro.errors import NotFoundError


# SC: generics — T is bound to Base and chosen by each subclass, so UserRepository.get returns
# `User | None` with no cast anywhere (Java: abstract class BaseRepository<T extends Base>).
# SC: abstract functions — `model` is abstract: BaseRepository itself cannot be instantiated.
class BaseRepository[T: Base](ABC):
    """CRUD over one entity type within the caller's session (the caller commits)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    @property
    @abstractmethod
    def model(self) -> type[T]:
        """The entity class this repository stores."""

    def get(self, entity_id: int) -> T | None:
        """The entity with this id, or None."""
        return self.session.get(self.model, entity_id)

    def require(self, entity_id: int) -> T:
        """The entity with this id; NotFoundError (404) if there is none."""
        entity = self.get(entity_id)
        if entity is None:
            raise NotFoundError(f"{self.model.__name__} {entity_id} does not exist")
        return entity

    def add(self, entity: T) -> T:
        """Persist a new entity and assign its id."""
        self.session.add(entity)
        self.session.flush()
        return entity

    def list(
        self,
        *filters: ColumnElement[bool],
        order_by: Sequence[Any] = (),
        limit: int | None = None,
        offset: int = 0,
    ) -> Sequence[T]:
        """Entities matching every filter, ordered by ``order_by`` (default: id)."""
        query = select(self.model).where(*filters).order_by(*(order_by or (self.model.id,)))
        if limit is not None:
            query = query.limit(limit)
        return self.session.scalars(query.offset(offset)).all()

    def count(self, *filters: ColumnElement[bool]) -> int:
        """How many entities match every filter."""
        query = select(func.count()).select_from(self.model).where(*filters)
        return int(self.session.scalar(query) or 0)

    def delete(self, entity_id: int) -> bool:
        """Remove the entity; False if it did not exist."""
        entity = self.get(entity_id)
        if entity is None:
            return False
        self.session.delete(entity)
        self.session.flush()
        return True
