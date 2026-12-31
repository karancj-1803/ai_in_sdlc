"""Patch a name everywhere the API layer looks it up."""
from contextlib import ExitStack, contextmanager
from unittest.mock import MagicMock, patch

from app.api import context, run_lifecycle
from app.api.routes import approvals, files, runs, settings, tickets
from app.services import approval_actions

API_MODULES = (context, run_lifecycle, approval_actions, approvals, files, runs, settings, tickets)


@contextmanager
def patch_api(name, *replacement, **mock_options):
    modules = [module for module in API_MODULES if hasattr(module, name)]
    assert modules, f"No API module defines {name!r}"
    value = replacement[0] if replacement else MagicMock(**mock_options)
    with ExitStack() as stack:
        for module in modules:
            stack.enter_context(patch.object(module, name, value))
        yield value
