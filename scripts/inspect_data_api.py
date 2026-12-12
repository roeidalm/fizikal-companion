#!/usr/bin/env python3
"""Recover selected data contracts from the installed Dart snapshot, offline.

The caller supplies DAE. No app, login, account storage or API is accessed.
The report is static evidence, not captured responses or a supported API spec.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from inspect_auth_snapshot import DEFAULT_APP, SANDBOX

CLASSES = 'fizikal$providers$classes_provider'
PURCHASES = 'fizikal$providers$purchases_provider'

# Parameter types and response projections were reviewed in reconstructed value
# flow. These assertions bind that review to functions/literals, not wire traffic.
SPECS = [
    ('schedule', CLASSES, 'ClassesProvider_getScheduleClasses', 'GET',
     '/classes/schedule/viewwithreplacements', ['date'], []),
    ('upcoming', CLASSES, 'ClassesProvider_getUpcomingClasses', 'GET',
     '/classes/upcoming/search',
     ['pageNum', 'pageSize', 'sortDirection', 'includeGroups', 'onlyTotalCount'], []),
    ('favorites', CLASSES, 'ClassesProvider_getFavoriteClasses', 'GET',
     '/classes/favorites/view', [], []),
    ('filters', CLASSES, 'ClassesProvider_getFilterOptions', 'GET',
     '/classes/schedule/filter', [], []),
    ('details', CLASSES, 'ClassesProvider_getClassDetails', 'GET',
     '/classes/details', ['id', 'date'], []),
    ('memberships', PURCHASES, 'PurchasesProvider_getPurchases', 'GET',
     '/purchases/search', [], []),
    ('seats', CLASSES, 'ClassesProvider_getSeatForm', 'GET',
     '/classes/registration/seatsform', ['classId', 'classDate'], []),
    ('tickets', CLASSES, 'ClassesProvider_getMultiticketsForm', 'GET',
     '/classes/registration/multiticketsform', ['classId', 'classDate'], []),
    ('register', CLASSES, 'ClassesProvider_addRegistration_2', 'GET',
     '/classes/registration/add',
     ['contractId', 'purchaseId', 'classId', 'classDate', 'seatId'], []),
    ('cancel_registration', CLASSES, 'ClassesProvider_removeRegistration', 'POST',
     '/classes/registration/remove', [], ['id']),
    ('join_waitlist', CLASSES, 'ClassesProvider_addToWaitingList', 'GET',
     '/classes/waitinglist/add', ['classId', 'classDate'], []),
    ('leave_waitlist', CLASSES, 'ClassesProvider_removeWaitingList', 'POST',
     '/classes/waitinglist/remove', [], ['classId', 'classDate']),
    ('register_multiple', CLASSES, 'ClassesProvider_multiticketAdd', 'POST',
     '/classes/registration/multiticketadd', [],
     ['contractId', 'purchaseId', 'classId', 'classDate', 'entriesAmount']),
]
MUTATIONS = {
    'register', 'cancel_registration', 'join_waitlist', 'leave_waitlist', 'register_multiple',
}
MODELS = [
    ('class', 'fizikal$models$classes$class_model', 'ClassModel_anon_closure'),
    ('details', 'fizikal$models$classes$class_details_model', 'ClassDetailsModel_fromJson'),
    ('membership', 'fizikal$models$purchases$purchase_model', 'PurchasesModel_anon_closure'),
    ('seats', 'fizikal$models$classes$class_seats_model', 'ClassSeatsModel_fromJson'),
    ('seat', 'fizikal$models$classes$class_seats_model', 'SeatModel_anon_closure'),
    ('tickets', 'fizikal$models$classes$registration_multiticket_model',
     'RegistrationMultiticketFormModel_fromJson'),
    ('ticket', 'fizikal$models$classes$registration_multiticket_model',
     'RegistrationMultiticketItemModel_anon_closure'),
]


def inspect(tool: Path, target: Path) -> dict:
    tool, target = tool.resolve(strict=True), target.resolve(strict=True)
    if sys.platform != 'darwin':
        raise RuntimeError('This wrapper requires macOS sandbox-exec.')
    target_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    tool_hash = hashlib.sha256(tool.read_bytes()).hexdigest()
    outputs: dict[str, str] = {}

    def run(*arguments: str) -> str:
        result = subprocess.run(
            ['/usr/bin/sandbox-exec', '-p', SANDBOX, str(tool), *arguments],
            capture_output=True, text=True, timeout=30,
            env={'PATH': '/usr/bin:/bin', 'DAE_LANG': 'en'},
        )
        if result.returncode:
            raise RuntimeError(f'DAE {arguments[0]} failed with exit {result.returncode}.')
        return result.stdout

    def body(library: str, name: str) -> str:
        if library not in outputs:
            outputs[library] = run('getlib', str(target), library)
        output = outputs[library]
        match = re.search(r'^dynamic ' + re.escape(name) + r'\(\) \{\n', output, re.M)
        if not match:
            raise RuntimeError(f'Function not recovered: {name}')
        end = output.find('\n}', match.end())
        if end < 0:
            raise RuntimeError(f'Incomplete function: {name}')
        return output[match.start():end + 2]

    def entry(code: str) -> str:
        match = re.search(r'// frame:.*// (0x[0-9a-f]+)', code)
        if not match:
            raise RuntimeError('No function entry marker was recovered.')
        return match.group(1)

    routes = []
    for operation, library, function, method, path, query, body_keys in SPECS:
        code = body(library, function)
        literals = re.findall(r'"([^"\n]*)" /\* pp\+', code)
        joined = ''.join(literals)
        if path not in joined or f'DioForNative_Object_DioMixin_{method.lower()}()' not in code:
            raise RuntimeError(f'Request evidence changed: {function}')
        for key in query:
            if not any(re.search(r'[?&]' + re.escape(key) + '=', literal) for literal in literals):
                raise RuntimeError(f'Query key not recovered: {function}.{key}')
        if not all(key in literals for key in body_keys):
            raise RuntimeError(f'Body keys not recovered: {function}')
        routes.append({
            'operation': operation, 'method': method, 'path': path,
            'effect': 'mutation' if operation in MUTATIONS else 'read',
            'query_keys': query, 'body_map_keys': body_keys,
            'optional_keys': ['seatId'] if operation == 'register' else [],
            'library': library, 'function': function, 'entry': entry(code),
            'authority': 'static-decompilation-and-manual-value-flow-review',
            'runtime_verified': False,
        })

    models = []
    for name, library, function in MODELS:
        code = body(library, function)
        keys = list(dict.fromkeys(
            re.findall(r'"([A-Za-z][A-Za-z0-9]*)" /\* pp\+', code)))
        models.append({'model': name, 'library': library, 'function': function,
                       'entry': entry(code), 'observed_keys': keys})

    class_model = body('fizikal$models$classes$class_model', 'ClassModel_anon_closure')
    button = body('fizikal$components$class_details_action_btn', 'ClassDetailsActionBtn_anon_closure_15')
    # Bind cancellation-ID interpretation to the reviewed slot/value path. The
    # closure suffix is DAE-generated and is specific to this artifact.
    if not all(token in class_model for token in [
        '"registrationId"', 'local_mb0 = x3;', 'x0 = local_mb0;', 'memSet(x3, 0xb7, x1)',
    ]):
        raise RuntimeError('Registration ID model field mapping changed.')
    if '0xb7' not in button or 'ClassesProvider_removeRegistration()' not in button:
        raise RuntimeError('Cancellation caller field mapping changed.')

    content_type = run('getmethod', str(target), 'ImplyContentTypeInterceptor.onRequest')
    if '"application/json"' not in content_type:
        raise RuntimeError('Dio default JSON content type was not recovered.')
    if target_hash != hashlib.sha256(target.read_bytes()).hexdigest():
        raise RuntimeError('The target changed during inspection.')
    if tool_hash != hashlib.sha256(tool.read_bytes()).hexdigest():
        raise RuntimeError('The analysis tool changed during inspection.')

    return {
        'schema_version': 1, 'analysis_kind': 'offline-static-dart-snapshot',
        'target_sha256': target_hash,
        'tool': {'name': 'dae', 'version_output': run('version').strip(), 'sha256': tool_hash,
                 'source': 'https://github.com/ejfkdev/dae'},
        'request_contracts': routes, 'model_projections': models,
        'identity_findings': {
            'occurrence': ['id', 'dateRequest'], 'membership': ['contractId', 'purchaseId'],
            'cancellation_id': (
                'ClassModel.registrationId, slot 0xb7, sent as string under body key id'),
        },
        'body_encoding': {
            'candidate': 'application/json', 'confidence': 'inferred',
            'basis': (
                'Provider passes maps; recovered Dio interceptor defaults to application/json.'),
            'runtime_verified': False,
            'map_value_types_reviewed': {
                'cancel_registration': {'id': 'string'},
                'leave_waitlist': {'classId': 'string', 'classDate': 'string'},
                'register_multiple': {'contractId': 'integer', 'purchaseId': 'integer',
                                      'classId': 'integer', 'classDate': 'string',
                                      'entriesAmount': 'integer'},
            },
        },
        'limitations': [
            'Reconstructed pseudocode is not original source or a captured API response.',
            'No authenticated account, OTP, SMS, API request or mutation was executed.',
            'Indirect calls remain unresolved; SDK profile is not an exact SDK patch identity.',
            'Date wire format, timezone, status/action semantics and server eligibility rules '
            'remain unverified.',
            'Upcoming is not established to mean confirmed bookings, '
            'nor to list all account registrations.',
            'Supported server credentials, network access and POST encoding '
            'need vendor/runtime validation.',
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dae', type=Path, required=True)
    parser.add_argument('--target', type=Path, default=DEFAULT_APP)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = json.dumps(inspect(args.dae, args.target), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report)
        print(f'Wrote {args.output}')
    else:
        print(report, end='')


if __name__ == '__main__':
    main()
