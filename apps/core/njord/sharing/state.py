"""The sharing switch and the home network it was turned on in, kept with the household."""

import json
from dataclasses import asdict, dataclass

from sqlalchemy.orm import Session

from njord.models import AppMeta
from njord.sharing.network import HomeNetwork

ON_KEY, HOME_KEY = "sharing.on", "sharing.home"


@dataclass(frozen=True)
class SharingSettings:
    on: bool
    home: HomeNetwork | None


def sharing_settings(s: Session) -> SharingSettings:
    on = s.get(AppMeta, ON_KEY)
    home = s.get(AppMeta, HOME_KEY)
    return SharingSettings(
        on=on is not None and on.value == "1",
        home=HomeNetwork(**json.loads(home.value)) if home is not None else None,
    )


def turn_on(s: Session, home: HomeNetwork) -> None:
    """Sharing on, at home being `home` (the network it is turned on in)."""
    s.merge(AppMeta(key=ON_KEY, value="1"))
    s.merge(AppMeta(key=HOME_KEY, value=json.dumps(asdict(home))))
    s.flush()


def turn_off(s: Session) -> None:
    s.merge(AppMeta(key=ON_KEY, value="0"))
    s.flush()
