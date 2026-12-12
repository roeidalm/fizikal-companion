"""Fizikal connection boundary. Imports and construction perform no I/O.

Account routes are statically recovered and await account validation.
No implicit authentication, refresh, retry, pagination or scheduling.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from .errors import (
    AuthenticationRequired, InvalidResponse, MutationOutcomeUnknown, ProviderError,
    TransportError, UpstreamAccessDenied, WritesDisabled,
)
from .models import (
    ClassDetails, ClassOccurrence, Membership, MutationResult, OccurrenceRef,
    Page, SeatsForm, TicketOptions, int_value, list_value, object_value, text_value,
)
from .requests import (
    API_BASE, Effect, Operation, RequestPlan, occurrence_plan, schedule_plan, upcoming_plan,
)

OBSERVED_APP_VERSION = "70.0.12133"
MAX_RESPONSE_BYTES = 1_048_576


@dataclass(frozen=True)
class Request:
    url: str = field(repr=False)
    headers: dict[str, str] = field(repr=False)
    method: str = "GET"
    effect: Effect = Effect.READ
    body: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes = field(repr=False)


class Transport(Protocol):
    def send(self, request: Request) -> Response: ...


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


class UrllibTransport:
    """One bounded request, normal TLS verification, no redirects or retries."""

    def __init__(self, *, timeout: float = 10.0) -> None:
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirects())

    def send(self, request: Request) -> Response:
        native_request = urllib.request.Request(
            request.url, headers=request.headers, method=request.method, data=request.body
        )
        try:
            native_response = self._opener.open(native_request, timeout=self.timeout)
        except urllib.error.HTTPError as response:
            native_response = response
        except (OSError, urllib.error.URLError):
            raise TransportError("The upstream request did not complete.") from None
        try:
            with native_response:
                body = native_response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise InvalidResponse("The upstream response exceeds the limit.")
                return Response(status=native_response.status, body=body)
        except OSError:
            raise TransportError("The upstream response could not be read.") from None


class FizikalClient:
    """Explicit current-account calls with writes disabled by default.

    allow_unverified_writes is a development gate, not evidence that server access
    or mutation contracts have been validated. A supported vendor connection is
    still needed. Device IDs and attestation are not fabricated by this adapter.
    A Cloudflare block stops all subsequent requests from this instance.
    """

    def __init__(
        self, *, transport: Transport | None = None, access_token: str | None = None,
        allow_unverified_writes: bool = False,
    ) -> None:
        if type(allow_unverified_writes) is not bool:
            raise ValueError("The write gate must be an explicit boolean.")
        if access_token is not None and (
            not isinstance(access_token, str) or not access_token.strip()
            or "\r" in access_token or "\n" in access_token
        ):
            raise ValueError("Invalid access token.")
        self._transport = transport if transport is not None else UrllibTransport()
        self._access_token = access_token
        self._allow_unverified_writes = allow_unverified_writes
        self._blocked = False

    @property
    def blocked(self) -> bool:
        return self._blocked

    def languages(self) -> Any:
        return self._request(RequestPlan(Operation.LANGUAGES))

    def profile(self) -> Any:
        return self._request(RequestPlan(Operation.PROFILE))

    def schedule(self, provider_date: str) -> Page[ClassOccurrence]:
        """One provider day; accepted date format/timezone is not confirmed."""
        return self._classes(self._data(self._request(schedule_plan(provider_date))))

    def upcoming(self, *, page_num: int, page_size: int,
                 include_groups: bool, only_total_count: bool = False) -> Page[ClassOccurrence]:
        """One page. Upcoming is a provider label, not a confirmed-booking filter."""
        plan = upcoming_plan(page_num=page_num, page_size=page_size,
                             include_groups=include_groups, only_total_count=only_total_count)
        data = self._data(self._request(plan))
        return self._classes(data, count_only=only_total_count)

    def favorites(self) -> Page[ClassOccurrence]:
        return self._classes(self._data(self._request(RequestPlan(Operation.FAVORITES))))

    def schedule_filters(self) -> dict[str, Any]:
        """Provider key/value options; no local meaning assigned to their codes."""
        data = self._data(self._request(RequestPlan(Operation.FILTERS)))
        return {key: list_value(data.get(key))
                for key in ("groups", "instructors", "dayParting", "levels")}

    def class_details(self, occurrence: OccurrenceRef) -> ClassDetails:
        return ClassDetails.from_json(self._data(self._request(
            occurrence_plan(Operation.DETAILS, occurrence))))

    def memberships(self) -> Page[Membership]:
        data = self._data(self._request(RequestPlan(Operation.MEMBERSHIPS)))
        return Page(tuple(Membership.from_json(row) for row in list_value(data.get("list"))),
                    no_results_text=text_value(data.get("NoResultsText")))

    def seats(self, occurrence: OccurrenceRef) -> SeatsForm:
        return SeatsForm.from_json(self._data(self._request(
            occurrence_plan(Operation.SEATS, occurrence))))

    def ticket_options(self, occurrence: OccurrenceRef) -> TicketOptions:
        return TicketOptions.from_json(self._data(self._request(
            occurrence_plan(Operation.TICKETS, occurrence))))

    def execute_mutation(self, plan: RequestPlan) -> MutationResult:
        """Execute an explicit plan once; ambiguous outcomes require reconciliation."""
        if plan.endpoint.effect != Effect.MUTATION:
            raise ValueError("A mutation plan is required.")
        payload = self._request(plan)
        try:
            return MutationResult.from_json(payload)
        except InvalidResponse:
            raise MutationOutcomeUnknown(
                "The mutation response is incomplete; reconcile account state before retrying."
            ) from None

    @staticmethod
    def _data(payload: Any) -> dict[str, Any]:
        envelope = object_value(payload)
        if envelope.get("success") is not True:
            raise InvalidResponse("The upstream success envelope is missing.")
        return object_value(envelope.get("data"))

    @staticmethod
    def _classes(data: dict[str, Any], *, count_only: bool = False) -> Page[ClassOccurrence]:
        # Missing is not empty. Only a count-only request may omit the list.
        rows = [] if count_only and "list" not in data else list_value(data.get("list"))
        count = int_value(data.get("totalCount"))
        if count_only and count is None:
            raise InvalidResponse("The requested upstream count is missing.")
        return Page(tuple(ClassOccurrence.from_json(row) for row in rows), count,
                    text_value(data.get("title")), text_value(data.get("noResultsText")))

    def _request(self, plan: RequestPlan) -> Any:
        endpoint = plan.endpoint
        mutation = endpoint.effect == Effect.MUTATION
        if self._blocked:
            raise UpstreamAccessDenied("Upstream access is blocked; requests are paused.")
        if mutation and not self._allow_unverified_writes:
            raise WritesDisabled("Mutation contracts need validation; writes are disabled.")
        if endpoint.authenticated and not self._access_token:
            raise AuthenticationRequired("A valid account session is required.")

        headers = {"Accept": "application/json", "Version": OBSERVED_APP_VERSION, "Language": "he"}
        if endpoint.authenticated:
            headers["Authorization"] = f"Bearer {self._access_token}"
        if mutation:
            headers["Cache-Control"] = "no-store"
        if endpoint.method == "POST":
            headers["Content-Type"] = "application/json"
        request = Request(plan.url, headers, endpoint.method, endpoint.effect, plan.body)
        try:
            response = self._transport.send(request)
        except (TransportError, InvalidResponse):
            if mutation:
                raise MutationOutcomeUnknown(
                    "The mutation may have reached the server; "
                    "reconcile account state before retrying."
                ) from None
            raise
        try:
            payload = json.loads(response.body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = None

        edge_block = isinstance(payload, dict) and (
            payload.get("cloudflare_error") is True or payload.get("error_code") == 1010
        )
        if edge_block:
            self._blocked = True
            raise UpstreamAccessDenied("The upstream access policy rejected this client.",
                                       status=response.status)
        if response.status == 401:
            raise AuthenticationRequired("The account session is not valid.", status=401)
        if not 200 <= response.status < 300:
            if mutation:
                raise MutationOutcomeUnknown(
                    "The mutation was not acknowledged; reconcile account state before retrying.",
                    status=response.status,
                )
            raise ProviderError("The upstream request was rejected.", status=response.status)
        if payload is None:
            error = MutationOutcomeUnknown if mutation else InvalidResponse
            raise error("The upstream response is not a supported JSON payload.")
        if isinstance(payload, dict) and payload.get("success") is False:
            raise ProviderError("The upstream operation was not accepted.", status=response.status)
        return payload
