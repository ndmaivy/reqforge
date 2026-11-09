from copy import deepcopy
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.exceptions import InvalidStateTransition
from app.db.models import User, UserNeed
from app.modules.needs.schemas import UserNeedUpdate
from app.modules.needs.service import UserNeedService
from tests.api.test_review_decision_history import _candidate_need, _project


@pytest.mark.parametrize("action", ["confirm", "reject", "update", "delete"])
def test_stale_need_session_reloads_before_transition_or_write(client, action):
    project = _project(client)
    need = _candidate_need(client, project, ai_generated=True)
    with client.app.state.session_factory() as stale:
        cached = stale.get(UserNeed, UUID(need))
        user = stale.scalar(select(User.id).where(User.email == "test@example.com"))
        route = f"/api/v1/projects/{project}/needs/{need}"
        assert client.post(f"{route}/confirm").status_code == 200
        before = deepcopy(client.get(f"{route}/review-decisions").json())
        assert cached.status.value == "CANDIDATE"
        service = UserNeedService(stale)
        with pytest.raises(InvalidStateTransition):
            if action == "update":
                service.update(
                    UUID(project), cached.id, UserNeedUpdate(description="Stale edit"), user
                )
            else:
                getattr(service, action)(UUID(project), cached.id, user)
        stale.rollback()
    assert client.get(f"{route}/review-decisions").json() == before
    assert client.get(route).json()["data"]["status"] == "CONFIRMED"
