"""Projection of observed Fizikal model keys, without invented business rules.

Status/action values, dates, balances and registration windows remain opaque.
In particular, upcoming does not imply booked and an acknowledgement does not
imply a confirmed booking. No timezone or Arbox policy is inferred here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from .errors import InvalidResponse


def positive_id(value: int) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError("A positive integer provider ID is required.")
    return value


def opaque_date(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n"):
        raise ValueError("A nonempty provider date string is required.")
    return value


@dataclass(frozen=True)
class OccurrenceRef:
    class_id: int
    class_date: str

    def __post_init__(self) -> None:
        positive_id(self.class_id)
        opaque_date(self.class_date)


@dataclass(frozen=True)
class MembershipRef:
    contract_id: int
    purchase_id: int

    def __post_init__(self) -> None:
        positive_id(self.contract_id)
        positive_id(self.purchase_id)


def object_value(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidResponse("An upstream object is missing or malformed.")
    return value


def list_value(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise InvalidResponse("An upstream list is missing or malformed.")
    return value


def text_value(value: Any) -> str | None:
    if value is not None and not isinstance(value, str):
        raise InvalidResponse("An upstream text field has an unsupported type.")
    return value


def int_value(value: Any) -> int | None:
    if value is not None and type(value) is not int:
        raise InvalidResponse("An upstream integer field has an unsupported type.")
    return value


def bool_value(value: Any) -> bool | None:
    if value is not None and type(value) is not bool:
        raise InvalidResponse("An upstream boolean field has an unsupported type.")
    return value


def _membership_ref(data: dict[str, Any]) -> MembershipRef | None:
    contract = int_value(data.get("contractId"))
    purchase = int_value(data.get("purchaseId"))
    if contract is not None and purchase is not None and contract > 0 and purchase > 0:
        return MembershipRef(contract, purchase)
    return None


@dataclass(frozen=True, repr=False)
class ClassOccurrence:
    class_id: int | None
    date_request: str | None
    title: str | None
    start_time: str | None
    end_time: str | None
    instructor_name: str | None
    location_name: str | None
    max_participants: int | None
    total_participants: int | None
    registration_id: int | None
    membership: MembershipRef | None
    customer_status_id: Any
    action: Any
    registration_start: Any
    server_date_time: Any
    waiting_list_position: Any
    seats_selection_available: bool | None
    source: dict[str, Any] = field(repr=False, compare=False)

    @property
    def ref(self) -> OccurrenceRef | None:
        if self.class_id is not None and self.class_id > 0 and self.date_request:
            return OccurrenceRef(self.class_id, self.date_request)
        return None

    @classmethod
    def from_json(cls, value: Any) -> ClassOccurrence:
        data = object_value(value)
        return cls(
            class_id=int_value(data.get("id")),
            date_request=text_value(data.get("dateRequest")),
            title=text_value(data.get("description")),
            start_time=text_value(data.get("startTime")),
            end_time=text_value(data.get("endTime")),
            instructor_name=text_value(data.get("instructorName")),
            location_name=text_value(data.get("locationName")),
            max_participants=int_value(data.get("maxParticipants")),
            total_participants=int_value(data.get("totalParticipants")),
            registration_id=int_value(data.get("registrationId")),
            membership=_membership_ref(data),
            customer_status_id=data.get("customerStatusId"),
            action=data.get("action"),
            registration_start=data.get("registrationStart"),
            server_date_time=data.get("serverDateTime"),
            waiting_list_position=data.get("customerWaitingListPosition"),
            seats_selection_available=bool_value(data.get("isSeatsSelectionAvailable")),
            source=dict(data),
        )


@dataclass(frozen=True, repr=False)
class Membership:
    ref: MembershipRef | None
    title: str | None
    description: str | None
    start_contract_date: Any
    end_contract_date: Any
    entries: Any
    entries_left: Any
    price: Any
    status_id: Any
    status_description: str | None
    actions: Any
    source: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_json(cls, value: Any) -> Membership:
        data = object_value(value)
        return cls(
            _membership_ref(data), text_value(data.get("title")),
            text_value(data.get("description")), data.get("startContractDate"),
            data.get("endContractDate"), data.get("entries"), data.get("entriesLeft"),
            data.get("price"), data.get("statusId"), text_value(data.get("statusDescription")),
            data.get("actions"), dict(data),
        )


T = TypeVar("T")


@dataclass(frozen=True, repr=False)
class Page(Generic[T]):
    items: tuple[T, ...]
    total_count: int | None = None
    title: str | None = None
    no_results_text: str | None = None


@dataclass(frozen=True, repr=False)
class ClassDetails:
    occurrence: ClassOccurrence | None
    description: str | None
    duration: Any
    required_equipments: Any
    participants: Any
    server_date_time: Any
    source: dict[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_json(cls, value: Any) -> ClassDetails:
        data = object_value(value)
        return cls(
            ClassOccurrence.from_json(data["class"]) if data.get("class") is not None else None,
            text_value(data.get("description")), data.get("duration"),
            data.get("requiredEquipments"), data.get("participants"),
            data.get("serverDateTime"), dict(data),
        )


@dataclass(frozen=True, repr=False)
class Seat:
    seat_id: int | None
    name: str | None
    is_available: bool | None

    @classmethod
    def from_json(cls, value: Any) -> Seat:
        data = object_value(value)
        return cls(int_value(data.get("id")), text_value(data.get("name")),
                   bool_value(data.get("isAvailable")))


@dataclass(frozen=True, repr=False)
class SeatsForm:
    seats: tuple[Seat, ...]
    image_url: str | None
    image: Any = field(repr=False)

    @classmethod
    def from_json(cls, value: Any) -> SeatsForm:
        data = object_value(value)
        return cls(tuple(Seat.from_json(row) for row in list_value(data.get("seatsList"))),
                   text_value(data.get("imageUrl")), data.get("image"))


def alias_value(data: dict[str, Any], lower: str, upper: str) -> Any:
    """The recovered multiticket code uses lower-key ?? upper-key, not truthiness."""
    value = data.get(lower)
    return value if value is not None else data.get(upper)


@dataclass(frozen=True, repr=False)
class TicketOption:
    ref: MembershipRef | None
    name: str | None
    entries: Any
    left_entries: Any

    @classmethod
    def from_json(cls, value: Any) -> TicketOption:
        data = object_value(value)
        normalized = {key: alias_value(data, key, key[0].upper() + key[1:])
                      for key in ("contractId", "purchaseId", "name", "entries", "leftEntries")}
        return cls(_membership_ref(normalized), text_value(normalized["name"]),
                   normalized["entries"], normalized["leftEntries"])


@dataclass(frozen=True, repr=False)
class TicketOptions:
    items: tuple[TicketOption, ...]
    no_results_text: str | None

    @classmethod
    def from_json(cls, value: Any) -> TicketOptions:
        data = object_value(value)
        return cls(
            tuple(TicketOption.from_json(row)
                  for row in list_value(alias_value(data, "list", "List"))),
            text_value(alias_value(data, "noResultText", "NoResultText")),
        )


@dataclass(frozen=True, repr=False)
class MutationResult:
    """Acknowledged response only. Consumers must reconcile the actual state."""

    acknowledged: bool
    occurrence: ClassOccurrence | None
    registration_id: int | None
    action_status: Any
    message: str | None

    @classmethod
    def from_json(cls, payload: Any) -> MutationResult:
        envelope = object_value(payload)
        if envelope.get("success") is not True:
            raise InvalidResponse("The mutation acknowledgement is missing.")
        # An explicit success can omit data; do not synthesize a booking from it.
        data = object_value(envelope["data"]) if envelope.get("data") is not None else {}
        occurrence = alias_value(data, "class", "Class")
        return cls(
            True, ClassOccurrence.from_json(occurrence) if occurrence is not None else None,
            int_value(alias_value(data, "registrationId", "RegistrationId")),
            alias_value(data, "actionStatus", "ActionStatus"),
            text_value(alias_value(data, "message", "Message")
                       if alias_value(data, "message", "Message") is not None
                       else envelope.get("message")),
        )
