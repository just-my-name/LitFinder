"""Interface implemented by every literature source."""
from __future__ import annotations

from abc import ABC, abstractmethod
import threading
from typing import Callable, Optional

from ..models import Paper

StatusCallback = Callable[[str], None]


class Source(ABC):
    """One official scholarly API.

    ``search`` must return normalised Paper objects and raise SourceError with
    a message that is safe to display to the user.
    """

    id: str = ""
    name: str = ""
    description: str = ""
    homepage: str = ""
    default_enabled: bool = True

    @abstractmethod
    def search(
        self,
        query: str,
        limit: int = 30,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
        on_status: Optional[StatusCallback] = None,
        cancel_event: Optional[threading.Event] = None,
        sort: str = "relevance",
    ) -> list[Paper]:
        raise NotImplementedError
