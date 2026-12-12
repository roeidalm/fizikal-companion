"""Offline contracts and domain edge cases, using explicitly synthetic data."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from holmes_companion.client import FizikalClient, Request, Response, UrllibTransport
from holmes_companion.errors import (
    AuthenticationRequired, InvalidResponse, MutationOutcomeUnknown, ProviderError,
    TransportError, UpstreamAccessDenied, WritesDisabled,
)
from holmes_companion.models import ClassOccurrence, MembershipRef, OccurrenceRef, TicketOptions
from holmes_companion.requests import (
    Effect, Operation, RequestPlan, cancellation_plan, multiple_registration_plan,
    occurrence_plan, registration_plan, schedule_plan, upcoming_plan,
)

FIXTURE = json.loads((Path(__file__).parent / "fixtures/synthetic_data_api.json").read_text())
OCCURRENCE = OccurrenceRef(701, "2030-03-29T08:15:00+03:00")
MEMBERSHIP = MembershipRef(201, 301)


class StubTransport:
    def __init__(self, payload=None, *, status=200, failure=None):
        self.response = Response(status, json.dumps(payload).encode())
        self.failure = failure
        self.requests: list[Request] = []

    def send(self, request):
        self.requests.append(request)
        if self.failure is not None:
            raise self.failure
        return self.response


class DataApiTests(unittest.TestCase):
    def setUp(self):
        # Any accidental unmocked urllib request fails before network access.
        blocker = patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("network"))
        blocker.start()
        self.addCleanup(blocker.stop)

    def client(self, fixture_name, *, writes=False):
        transport = StubTransport(FIXTURE[fixture_name])
        return FizikalClient(transport=transport, access_token="synthetic-token",
                             allow_unverified_writes=writes), transport

    def test_same_class_on_two_dates_has_two_occurrence_identities(self):
        client, transport = self.client("schedule")
        page = client.schedule("2030-03-29 00:00:00.000")
        first, second = page.items
        self.assertEqual(first.class_id, second.class_id)
        self.assertNotEqual(first.ref, second.ref)
        self.assertEqual(first.ref, OCCURRENCE)
        query = parse_qs(urlsplit(transport.requests[0].url).query)
        self.assertEqual(query, {"date": ["2030-03-29 00:00:00.000"]})
        self.assertEqual(urlsplit(transport.requests[0].url).path,
                         "/app/v1/classes/schedule/viewwithreplacements")

    def test_unknown_status_window_and_actions_are_preserved_without_guessing(self):
        client, _ = self.client("schedule")
        first, second = client.schedule("2030-03-29").items
        self.assertEqual(first.customer_status_id, 999)
        self.assertEqual(first.action, {"unknownFutureAction": True})
        self.assertEqual(first.registration_start, "provider-specific-window")
        self.assertEqual(first.server_date_time, "provider-specific-clock")
        self.assertEqual(first.total_participants, 0)
        self.assertIsNone(second.total_participants)
        self.assertEqual(first.membership, MEMBERSHIP)
        self.assertNotIn(first.title, repr(first))

    def test_memberships_preserve_both_ids_and_zero_versus_unknown_balance(self):
        client, transport = self.client("memberships")
        first, second = client.memberships().items
        self.assertEqual(first.ref, MEMBERSHIP)
        self.assertEqual(second.ref, MembershipRef(201, 302))
        self.assertEqual(first.entries_left, 0)
        self.assertIsNone(second.entries_left)
        self.assertEqual(first.price, "100.00")
        self.assertEqual(first.status_id, 999)
        self.assertTrue(transport.requests[0].url.endswith("/purchases/search"))

    def test_missing_identity_is_not_invented_from_class_date_or_title(self):
        self.assertIsNone(ClassOccurrence.from_json({"id": 701, "date": "2030-03-29"}).ref)
        self.assertIsNone(ClassOccurrence.from_json({"dateRequest": OCCURRENCE.class_date}).ref)

    def test_occurrence_requests_preserve_full_date_offset_and_reserved_characters(self):
        ref = OccurrenceRef(701, "2030-03-29 08:15:00+03:00&extra=value")
        for operation, id_key, date_key in [
            (Operation.DETAILS, "id", "date"), (Operation.SEATS, "classId", "classDate"),
            (Operation.TICKETS, "classId", "classDate"),
        ]:
            with self.subTest(operation=operation):
                query = parse_qs(urlsplit(occurrence_plan(operation, ref).url).query)
                self.assertEqual(query, {id_key: ["701"], date_key: [ref.class_date]})

    def test_details_and_seats_return_domain_projections(self):
        client, _ = self.client("details")
        details = client.class_details(OCCURRENCE)
        self.assertEqual(details.occurrence.ref, OCCURRENCE)
        self.assertEqual(details.duration, 45)
        client, _ = self.client("seats")
        self.assertEqual([seat.is_available for seat in client.seats(OCCURRENCE).seats],
                         [True, False, None])

    def test_multiticket_casing_and_zero_balance_are_not_lost(self):
        client, _ = self.client("tickets")
        first, second = client.ticket_options(OCCURRENCE).items
        self.assertEqual(first.ref, MEMBERSHIP)
        self.assertEqual(first.left_entries, 0)
        self.assertIsNone(second.left_entries)
        mixed = {"list": [{"contractId": 201, "purchaseId": 301,
                            "leftEntries": 0, "LeftEntries": 20}], "List": []}
        self.assertEqual(TicketOptions.from_json(mixed).items[0].left_entries, 0)

    def test_favorites_and_filter_options_are_reads_with_distinct_shapes(self):
        client, transport = self.client("schedule")
        self.assertEqual(len(client.favorites().items), 2)
        self.assertTrue(transport.requests[0].url.endswith("/classes/favorites/view"))
        filters = {"groups": [{"key": 901, "value": "דוגמה"}],
                   "instructors": [], "dayParting": [], "levels": []}
        transport.response = Response(200, json.dumps({"success": True, "data": filters}).encode())
        self.assertEqual(client.schedule_filters(), filters)
        self.assertTrue(transport.requests[1].url.endswith("/classes/schedule/filter"))
        self.assertTrue(all(request.effect == Effect.READ for request in transport.requests))

    def test_string_configuration_cannot_accidentally_enable_writes(self):
        for value in ["false", "true", 1, None]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                FizikalClient(allow_unverified_writes=value)

    def test_one_upcoming_page_and_explicit_flags_do_not_trigger_pagination(self):
        transport = StubTransport({"success": True, "data": {"list": [], "totalCount": 500}})
        client = FizikalClient(transport=transport, access_token="synthetic-token")
        page = client.upcoming(page_num=2, page_size=20, include_groups=True)
        self.assertEqual(page.total_count, 500)
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(parse_qs(urlsplit(transport.requests[0].url).query), {
            "pageNum": ["2"], "pageSize": ["20"], "sortDirection": ["ASC"],
            "includeGroups": ["true"], "onlyTotalCount": ["false"],
        })

    def test_only_count_can_omit_list_but_requires_count(self):
        transport = StubTransport({"success": True, "data": {"totalCount": 0}})
        client = FizikalClient(transport=transport, access_token="synthetic-token")
        page = client.upcoming(
            page_num=1, page_size=1, include_groups=False, only_total_count=True)
        self.assertEqual(page.items, ())
        self.assertEqual(page.total_count, 0)
        with self.assertRaises(InvalidResponse):
            client.upcoming(page_num=1, page_size=1, include_groups=False)
        transport.response = Response(200, b'{"success":true,"data":{}}')
        with self.assertRaises(InvalidResponse):
            client.upcoming(
                page_num=1, page_size=1, include_groups=False, only_total_count=True)

    def test_missing_malformed_or_partial_envelope_is_not_empty_success(self):
        for data in [{}, {"success": True}, {"success": True, "data": {}},
                     {"success": True, "data": {"list": None}},
                     {"success": True, "data": {"list": ["wrong"]}}]:
            with self.subTest(data=data):
                client = FizikalClient(
                    transport=StubTransport(data), access_token="synthetic-token")
                with self.assertRaises(InvalidResponse):
                    client.memberships()

    def test_all_new_account_reads_require_session_before_transport(self):
        transport = StubTransport({})
        client = FizikalClient(transport=transport)
        calls = [lambda: client.schedule("2030-03-29"), client.memberships, client.favorites,
                 client.schedule_filters, lambda: client.class_details(OCCURRENCE),
                 lambda: client.seats(OCCURRENCE), lambda: client.ticket_options(OCCURRENCE),
                 lambda: client.upcoming(page_num=1, page_size=20, include_groups=False)]
        for call in calls:
            with self.assertRaises(AuthenticationRequired):
                call()
        self.assertEqual(transport.requests, [])

    def test_get_mutations_and_posts_are_all_gated_before_transport(self):
        transport = StubTransport(FIXTURE["mutation"])
        client = FizikalClient(transport=transport, access_token="synthetic-token")
        for plan in [registration_plan(OCCURRENCE, MEMBERSHIP), cancellation_plan(9001),
                     occurrence_plan(Operation.JOIN_WAITLIST, OCCURRENCE),
                     occurrence_plan(Operation.LEAVE_WAITLIST, OCCURRENCE),
                     multiple_registration_plan(OCCURRENCE, MEMBERSHIP, entries_amount=2)]:
            with self.subTest(operation=plan.operation), self.assertRaises(WritesDisabled):
                client.execute_mutation(plan)
        self.assertEqual(transport.requests, [])

    def test_registration_plan_requires_both_membership_ids_and_optional_seat(self):
        plan = registration_plan(OCCURRENCE, MEMBERSHIP, seat_id=41)
        query = parse_qs(urlsplit(plan.url).query)
        self.assertEqual(query, {"contractId": ["201"], "purchaseId": ["301"],
                                 "classId": ["701"], "classDate": [OCCURRENCE.class_date],
                                 "seatId": ["41"]})
        self.assertEqual(plan.endpoint.effect, Effect.MUTATION)
        self.assertEqual(plan.endpoint.method, "GET")
        without_seat = registration_plan(OCCURRENCE, MEMBERSHIP)
        self.assertNotIn("seatId", parse_qs(urlsplit(without_seat.url).query))

    def test_cancellation_uses_registration_id_and_posts_observed_string_type(self):
        client, transport = self.client("mutation", writes=True)
        client.execute_mutation(cancellation_plan(9001))
        request = transport.requests[0]
        self.assertEqual(json.loads(request.body), {"id": "9001"})
        self.assertTrue(request.url.endswith("/classes/registration/remove"))
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.headers["Content-Type"], "application/json")

    def test_other_post_map_value_types_follow_static_findings(self):
        leave = occurrence_plan(Operation.LEAVE_WAITLIST, OCCURRENCE)
        self.assertEqual(json.loads(leave.body),
                         {"classId": "701", "classDate": OCCURRENCE.class_date})
        multiple = multiple_registration_plan(OCCURRENCE, MEMBERSHIP, entries_amount=2)
        self.assertEqual(json.loads(multiple.body), {
            "contractId": 201, "purchaseId": 301, "classId": 701,
            "classDate": OCCURRENCE.class_date, "entriesAmount": 2,
        })

    def test_get_mutation_is_marked_no_store_and_acknowledgement_is_not_booked(self):
        client, transport = self.client("mutation", writes=True)
        result = client.execute_mutation(registration_plan(OCCURRENCE, MEMBERSHIP))
        self.assertTrue(result.acknowledged)
        self.assertEqual(result.action_status, 999)
        self.assertEqual(result.occurrence.customer_status_id, 999)
        self.assertEqual(result.registration_id, 9001)
        self.assertEqual(transport.requests[0].headers["Cache-Control"], "no-store")
        self.assertEqual(transport.requests[0].effect, Effect.MUTATION)
        self.assertNotIn("synthetic-token", repr(transport.requests[0]))
        self.assertNotIn(OCCURRENCE.class_date, repr(registration_plan(OCCURRENCE, MEMBERSHIP)))

    def test_mutation_timeout_is_unknown_and_never_retried(self):
        transport = StubTransport(failure=TransportError("sensitive-upstream-text"))
        client = FizikalClient(
            transport=transport, access_token="synthetic-token", allow_unverified_writes=True)
        with self.assertRaises(MutationOutcomeUnknown) as error:
            client.execute_mutation(registration_plan(OCCURRENCE, MEMBERSHIP))
        self.assertFalse(error.exception.retryable)
        self.assertNotIn("sensitive-upstream-text", str(error.exception))
        self.assertEqual(len(transport.requests), 1)

    def test_ambiguous_mutation_responses_need_reconciliation(self):
        cases = [(200, b"<html>proxy</html>"), (502, b"{}"), (302, b"{}"),
                 (200, b"{}"), (200, b'{"success":true,"data":{"class":"wrong"}}')]
        for status, body in cases:
            with self.subTest(status=status, body=body):
                transport = StubTransport()
                transport.response = Response(status, body)
                client = FizikalClient(
                    transport=transport, access_token="synthetic-token",
                    allow_unverified_writes=True)
                with self.assertRaises(MutationOutcomeUnknown):
                    client.execute_mutation(cancellation_plan(9001))
                self.assertEqual(len(transport.requests), 1)

    def test_explicit_rejection_is_not_falsely_reported_as_acknowledgement(self):
        transport = StubTransport({"success": False, "message": "private error"})
        client = FizikalClient(
            transport=transport, access_token="synthetic-token", allow_unverified_writes=True)
        with self.assertRaises(ProviderError) as error:
            client.execute_mutation(registration_plan(OCCURRENCE, MEMBERSHIP))
        self.assertNotIsInstance(error.exception, MutationOutcomeUnknown)
        self.assertNotIn("private error", str(error.exception))

    def test_block_on_mutation_pauses_subsequent_reads_and_writes(self):
        transport = StubTransport({"cloudflare_error": True, "error_code": 1010}, status=403)
        client = FizikalClient(
            transport=transport, access_token="synthetic-token", allow_unverified_writes=True)
        with self.assertRaises(UpstreamAccessDenied):
            client.execute_mutation(registration_plan(OCCURRENCE, MEMBERSHIP))
        with self.assertRaises(UpstreamAccessDenied):
            client.memberships()
        with self.assertRaises(UpstreamAccessDenied):
            client.execute_mutation(cancellation_plan(9001))
        self.assertEqual(len(transport.requests), 1)

    def test_invalid_references_fail_locally(self):
        for invalid in [0, -1, True, "701"]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                OccurrenceRef(invalid, OCCURRENCE.class_date)
        with self.assertRaises(ValueError):
            MembershipRef(201, 0)
        with self.assertRaises(ValueError):
            schedule_plan("")
        with self.assertRaises(ValueError):
            upcoming_plan(page_num=1, page_size=20, include_groups="false", only_total_count=False)

    def test_read_plan_cannot_be_accidentally_executed_as_mutation(self):
        client, transport = self.client("schedule", writes=True)
        with self.assertRaises(ValueError):
            client.execute_mutation(RequestPlan(Operation.MEMBERSHIPS))
        self.assertEqual(transport.requests, [])

    def test_transport_delivers_post_body_and_never_follows_redirect(self):
        seen = []

        class NativeResponse:
            status = 200

            def __enter__(self): return self
            def __exit__(self, *args): return None
            def read(self, limit): return b"{}"

        def opened(native_request, **kwargs):
            seen.append(native_request)
            return NativeResponse()

        transport = UrllibTransport()
        plan = cancellation_plan(9001)
        with patch.object(transport._opener, "open", side_effect=opened):
            transport.send(Request(plan.url, {"Content-Type": "application/json"}, "POST",
                                   Effect.MUTATION, plan.body))
        self.assertEqual(seen[0].get_method(), "POST")
        self.assertEqual(json.loads(seen[0].data), {"id": "9001"})
        redirect = next(handler for handler in transport._opener.handlers
                        if hasattr(handler, "redirect_request"))
        self.assertIsNone(redirect.redirect_request(
            seen[0], None, 302, "", {}, "https://example.org"))


if __name__ == "__main__":
    unittest.main()
