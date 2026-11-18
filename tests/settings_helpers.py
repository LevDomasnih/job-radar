from job_radar.platform.models import Settings
from job_radar.platform.discovery import DiscoverySearch


def saved_searches():
    """An explicitly chosen historical query for established workspace fixtures."""
    return [DiscoverySearch(name='Backend engineering', query='backend OR software', geography='anywhere')]


def configured(store, owner, **changes):
    """Explicitly preserve the fixture's CV/target while changing run options."""
    return Settings.model_validate(store.settings(owner).model_dump() | changes)
