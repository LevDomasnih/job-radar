from job_radar.platform.models import Settings


def configured(store, owner, **changes):
    """Explicitly preserve the fixture's CV/target while changing run options."""
    return Settings.model_validate(store.settings(owner).model_dump() | changes)
