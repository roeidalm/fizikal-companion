#!/usr/bin/env python3
"""Read selected shipped literals; never launch the app or contact its API.

Output is a candidate inventory, not a recovered HTTP contract. Only explicitly
selected API path families and marker names are emitted; session files, keys,
arbitrary URLs, and user data are never read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import plistlib
import re
from pathlib import Path

DEFAULT_APP = Path('/Applications/Holmes Place.app/Wrapper/Runner.app')
PATH_PATTERN = re.compile(
    r'^/?(?:login|classes|customer|branch|purchases|recovery)/'
    r'[A-Za-z][A-Za-z0-9/]*(?:\?[A-Za-z][A-Za-z0-9]*=(?:[0-9]+)?)?$'
)
MARKERS = {
    'Authorization', 'Bearer ', 'accessToken', 'refreshToken',
    'x-firebase-appcheck', 'X-Firebase-AppCheck', 'requiresRecaptcha',
    'warmUpAppCheck', 'verifyOtp', 'tryAutoLogin', 'organizationId',
    'companyId', 'branchId', 'customerId', 'contractId', 'classId',
    'registrationId', 'RegistrationId', 'seatId', 'registrationStart',
    'registrationStartMinutesTimer', 'customerWaitingListPosition',
    'isRegistered', 'cancellationInfo2',
}
QUERY_PATTERN = re.compile(r'^&[A-Za-z][A-Za-z0-9]*=(?:[0-9]+)?$')
QUERY_NAMES = {
    'classId', 'classDate', 'seatId', 'contractId', 'refContractId',
    'companyId', 'branchId', 'OrganizationId', 'authenticationTypeId',
    'loginCompanyId', 'loginBranchId', 'accessToCustomerId',
    'accessToCompanyId', 'accessToBranchId', 'customerId',
    'fromDate', 'toDate', 'pageNum', 'pageSize', 'reasonId', 'id', 'Id',
}


def inspect(app: Path) -> dict:
    app = app.resolve(strict=True)
    info_path = app / 'Info.plist'
    info_bytes = info_path.read_bytes()
    info = plistlib.loads(info_bytes)
    binary = app / 'Frameworks/App.framework/App'
    data = binary.read_bytes()
    literals = [
        (match.start(), match.group().decode('ascii'))
        for match in re.finditer(rb'[\x20-\x7e]{4,}', data)
    ]

    def select(predicate):
        return [
            {'file_offset': hex(offset), 'literal': value}
            for offset, value in literals if predicate(value)
        ]

    return {
        'schema_version': 1,
        'analysis_kind': 'static-selected-ascii-literals',
        'app': {
            'bundle_identifier': info.get('CFBundleIdentifier'),
            'version': info.get('CFBundleShortVersionString'),
            'build': info.get('CFBundleVersion'),
            'info_plist_sha256': hashlib.sha256(info_bytes).hexdigest(),
            'binary_relative_path': str(binary.relative_to(app)),
            'binary_sha256': hashlib.sha256(data).hexdigest(),
            'binary_bytes': len(data),
        },
        'base_url_candidates': select(
            lambda value: bool(re.fullmatch(
                r'https://api\.fizikal\.co\.il/[A-Za-z0-9/]+', value
            ))
        ),
        'path_candidates': [
            {**row, 'http_method': None, 'runtime_verified': False}
            for row in select(lambda value: bool(PATH_PATTERN.fullmatch(value)))
        ],
        'query_fragments': select(
            lambda value: bool(QUERY_PATTERN.fullmatch(value))
            and value[1:].split('=', 1)[0] in QUERY_NAMES
        ),
        'selected_marker_names': select(lambda value: value in MARKERS),
        'fizikal_package_uri_count': sum(
            value.startswith('package:fizikal/') for _, value in literals
        ),
        'limitations': [
            'Strings may be unused, partial, duplicated, or contain runtime suffixes.',
            'No HTTP methods, payloads, headers, or path composition are established.',
            'No app execution, login, server request, or decompilation was performed.',
            'App Check and reCAPTCHA markers do not prove server enforcement.',
            'ASCII scanning misses UTF-16, computed, encoded, and non-ASCII strings.',
            'An exhausted scan does not establish a complete application inventory.',
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=DEFAULT_APP)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = inspect(args.app)
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized)
        print(json.dumps({
            'output': str(args.output),
            'binary_sha256': result['app']['binary_sha256'],
            'path_candidates': len(result['path_candidates']),
            'package_uri_count': result['fizikal_package_uri_count'],
        }))
    else:
        print(serialized, end='')


if __name__ == '__main__':
    main()
