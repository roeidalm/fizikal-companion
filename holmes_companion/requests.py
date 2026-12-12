"""Credential-free request plans for recovered routes.

GET is not a read guarantee: registration and joining a waitlist mutate state.
Dates are opaque provider strings; retain dateRequest from the selected class.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from urllib.parse import urlencode

from .models import MembershipRef, OccurrenceRef, opaque_date, positive_id

API_BASE = "https://api.fizikal.co.il/app/v1"


class Effect(str, Enum):
    READ = "read"
    MUTATION = "mutation"


class Operation(str, Enum):
    LANGUAGES = "languages"
    PROFILE = "profile"
    SCHEDULE = "schedule"
    UPCOMING = "upcoming"
    FAVORITES = "favorites"
    FILTERS = "filters"
    DETAILS = "details"
    MEMBERSHIPS = "memberships"
    SEATS = "seats"
    TICKETS = "tickets"
    REGISTER = "register"
    CANCEL_REGISTRATION = "cancel_registration"
    JOIN_WAITLIST = "join_waitlist"
    LEAVE_WAITLIST = "leave_waitlist"
    REGISTER_MULTIPLE = "register_multiple"


@dataclass(frozen=True)
class Endpoint:
    path: str
    method: str = "GET"
    effect: Effect = Effect.READ
    authenticated: bool = True


ENDPOINTS = {
    Operation.LANGUAGES: Endpoint("/login/languages", authenticated=False),
    Operation.PROFILE: Endpoint("/customer/personalDetails/view"),
    Operation.SCHEDULE: Endpoint("/classes/schedule/viewwithreplacements"),
    Operation.UPCOMING: Endpoint("/classes/upcoming/search"),
    Operation.FAVORITES: Endpoint("/classes/favorites/view"),
    Operation.FILTERS: Endpoint("/classes/schedule/filter"),
    Operation.DETAILS: Endpoint("/classes/details"),
    Operation.MEMBERSHIPS: Endpoint("/purchases/search"),
    Operation.SEATS: Endpoint("/classes/registration/seatsform"),
    Operation.TICKETS: Endpoint("/classes/registration/multiticketsform"),
    Operation.REGISTER: Endpoint("/classes/registration/add", effect=Effect.MUTATION),
    Operation.CANCEL_REGISTRATION: Endpoint(
        "/classes/registration/remove", "POST", Effect.MUTATION),
    Operation.JOIN_WAITLIST: Endpoint("/classes/waitinglist/add", effect=Effect.MUTATION),
    Operation.LEAVE_WAITLIST: Endpoint("/classes/waitinglist/remove", "POST", Effect.MUTATION),
    Operation.REGISTER_MULTIPLE: Endpoint(
        "/classes/registration/multiticketadd", "POST", Effect.MUTATION),
}


@dataclass(frozen=True)
class RequestPlan:
    operation: Operation
    parameters: tuple[tuple[str, str | int], ...] = field(default=(), repr=False)

    @property
    def endpoint(self) -> Endpoint:
        return ENDPOINTS[self.operation]

    @property
    def url(self) -> str:
        suffix = ("?" + urlencode(self.parameters)
                  if self.parameters and self.endpoint.method == "GET" else "")
        return API_BASE + self.endpoint.path + suffix

    @property
    def body(self) -> bytes | None:
        if self.endpoint.method != "POST":
            return None
        # Inferred from the recovered Dio JSON default; not a runtime capture.
        return json.dumps(dict(self.parameters), separators=(",", ":"), ensure_ascii=False).encode()


def schedule_plan(provider_date: str) -> RequestPlan:
    return RequestPlan(Operation.SCHEDULE, (("date", opaque_date(provider_date)),))


def upcoming_plan(*, page_num: int, page_size: int,
                  include_groups: bool, only_total_count: bool) -> RequestPlan:
    positive_id(page_num)
    positive_id(page_size)
    if type(include_groups) is not bool or type(only_total_count) is not bool:
        raise ValueError("Upcoming flags must be explicit booleans.")
    return RequestPlan(Operation.UPCOMING, (
        ("pageNum", page_num), ("pageSize", page_size), ("sortDirection", "ASC"),
        ("includeGroups", str(include_groups).lower()),
        ("onlyTotalCount", str(only_total_count).lower()),
    ))


def occurrence_plan(operation: Operation, occurrence: OccurrenceRef) -> RequestPlan:
    if operation not in {Operation.DETAILS, Operation.SEATS, Operation.TICKETS,
                         Operation.JOIN_WAITLIST, Operation.LEAVE_WAITLIST}:
        raise ValueError("This operation does not accept an occurrence-only plan.")
    if operation == Operation.DETAILS:
        parameters = (("id", occurrence.class_id), ("date", occurrence.class_date))
    else:
        # The remove-waitlist map stringifies the ID; query interpolation does so naturally.
        class_id = (str(occurrence.class_id)
                    if operation == Operation.LEAVE_WAITLIST else occurrence.class_id)
        parameters = (("classId", class_id), ("classDate", occurrence.class_date))
    return RequestPlan(operation, parameters)


def registration_plan(occurrence: OccurrenceRef, membership: MembershipRef,
                      *, seat_id: int | None = None) -> RequestPlan:
    parameters = (("contractId", membership.contract_id), ("purchaseId", membership.purchase_id),
                  ("classId", occurrence.class_id), ("classDate", occurrence.class_date))
    if seat_id is not None:
        parameters += (("seatId", positive_id(seat_id)),)
    return RequestPlan(Operation.REGISTER, parameters)


def cancellation_plan(registration_id: int) -> RequestPlan:
    # UI callers read ClassModel's registrationId (0xb7), not its class id.
    return RequestPlan(Operation.CANCEL_REGISTRATION, (("id", str(positive_id(registration_id))),))


def multiple_registration_plan(occurrence: OccurrenceRef, membership: MembershipRef,
                               *, entries_amount: int) -> RequestPlan:
    return RequestPlan(Operation.REGISTER_MULTIPLE, (
        ("contractId", membership.contract_id), ("purchaseId", membership.purchase_id),
        ("classId", occurrence.class_id), ("classDate", occurrence.class_date),
        ("entriesAmount", positive_id(entries_amount)),
    ))
