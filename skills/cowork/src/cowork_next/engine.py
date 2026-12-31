from .store import Store
from .participants import Participants
from .policy import Policy
from .communication import Communication
from .requests import Requests
from .knowledge import Knowledge
from .presentation import Presentation
from .observer import Observer
from .overview import Overview
from .views import Views
from .legacy_v3 import LegacyV3


class Engine(LegacyV3, Participants, Policy, Communication, Requests, Knowledge, Presentation, Observer, Overview, Views, Store):
    """Explicit, statically composed modules sharing a transactional store.

    No dynamically loaded code and no model/network calls. Actor IDs are a cooperation
    boundary, not a security sandbox against another process running as the same user.
    """
