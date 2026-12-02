"""Dependencies: one database session per request, services built on it, and the current user."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from synchro.config import Settings
from synchro.domain.entities import User
from synchro.errors import AuthError
from synchro.repositories.database import Database
from synchro.repositories.entity_repositories import (
    ComparisonRepository,
    DecisionRepository,
    IncidentRepository,
    MetricRepository,
    NetworkRepository,
    RunRepository,
    ScenarioRepository,
    UserRepository,
)
from synchro.runtime.broadcaster import LiveStreamBroadcaster
from synchro.runtime.messages import RunLauncher
from synchro.security.passwords import PasswordHasher
from synchro.security.throttle import LoginThrottle
from synchro.security.tokens import TokenService
from synchro.services.analytics_service import AnalyticsService, ReportExporter
from synchro.services.auth_service import AuthService
from synchro.services.network_service import NetworkService
from synchro.services.scenario_service import ScenarioService
from synchro.services.simulation_service import IncidentService, SimulationService
from synchro.services.user_service import UserService


@dataclass(frozen=True, slots=True)
class AppContext:
    """The objects that live as long as the application (``app.state.context``)."""

    settings: Settings
    database: Database
    launcher: RunLauncher
    broadcaster: LiveStreamBroadcaster
    hasher: PasswordHasher
    tokens: TokenService
    throttle: LoginThrottle


def get_context(request: Request) -> AppContext:
    """The application's context."""
    context = request.app.state.context
    assert isinstance(context, AppContext)
    return context


Context = Annotated[AppContext, Depends(get_context)]


def get_session(context: Context) -> Iterator[Session]:
    """A session that commits when the handler succeeds and rolls back when it raises."""
    with context.database.session() as session:
        yield session


# scope="function": commit BEFORE the response is sent. With the default scope the commit happens
# after it, and a client's next request might not see what it was just told had been saved.
DbSession = Annotated[Session, Depends(get_session, scope="function")]


# --------------------------------------------------------------------------------- services
def get_auth_service(context: Context, session: DbSession) -> AuthService:
    """AuthService for this request."""
    return AuthService(UserRepository(session), context.hasher, context.tokens, context.throttle)


def get_user_service(context: Context, session: DbSession) -> UserService:
    """UserService for this request."""
    return UserService(UserRepository(session), context.hasher)


def get_network_service(context: Context, session: DbSession) -> NetworkService:
    """NetworkService for this request."""
    return NetworkService(NetworkRepository(session), context.settings)


Networks = Annotated[NetworkService, Depends(get_network_service)]


def get_scenario_service(
    context: Context, session: DbSession, networks: Networks
) -> ScenarioService:
    """ScenarioService for this request."""
    return ScenarioService(
        ScenarioRepository(session), RunRepository(session), networks, context.settings
    )


def get_simulation_service(context: Context, session: DbSession) -> SimulationService:
    """SimulationService for this request."""
    return SimulationService(
        RunRepository(session),
        ScenarioRepository(session),
        IncidentRepository(session),
        DecisionRepository(session),
        MetricRepository(session),
        context.launcher,
        context.settings,
    )


Simulations = Annotated[SimulationService, Depends(get_simulation_service)]


def get_incident_service(
    context: Context, session: DbSession, networks: Networks
) -> IncidentService:
    """IncidentService for this request."""
    return IncidentService(
        RunRepository(session),
        IncidentRepository(session),
        networks,
        context.launcher,
        context.settings,
    )


def get_analytics_service(session: DbSession, simulation: Simulations) -> AnalyticsService:
    """AnalyticsService for this request."""
    return AnalyticsService(RunRepository(session), ComparisonRepository(session), simulation)


def get_report_exporter() -> ReportExporter:
    """ReportExporter (stateless)."""
    return ReportExporter()


Auth = Annotated[AuthService, Depends(get_auth_service)]
Users = Annotated[UserService, Depends(get_user_service)]
Scenarios = Annotated[ScenarioService, Depends(get_scenario_service)]
Incidents = Annotated[IncidentService, Depends(get_incident_service)]
Analytics = Annotated[AnalyticsService, Depends(get_analytics_service)]
Exporter = Annotated[ReportExporter, Depends(get_report_exporter)]


# ------------------------------------------------------------------------------ current user
_bearer = HTTPBearer(auto_error=False, description="JWT from POST /api/auth/login")


def current_user(
    auth: Auth,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    """The caller; AuthError (401) without a valid token."""
    if credentials is None:
        raise AuthError("Sign in first: no access token was sent")
    return auth.user_for_token(credentials.credentials)
