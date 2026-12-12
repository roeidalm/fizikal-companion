#!/usr/bin/env python3
"""Derive selected integration facts with a caller-supplied DAE executable.

DAE parses the chosen Mach-O, never the running app. On macOS it runs with
network and filesystem writes denied. The report omits challenge thresholds,
configuration key values, full decompilation, and any session data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_APP = Path('/Applications/Holmes Place.app/Wrapper/Runner.app/Frameworks/App.framework/App')
SANDBOX = '(version 1)\n(allow default)\n(deny network*)\n(deny file-write*)\n'


def inspect(tool: Path, target: Path) -> dict:
    tool = tool.resolve(strict=True)
    target = target.resolve(strict=True)
    if sys.platform != 'darwin':
        raise RuntimeError('This wrapper currently requires macOS sandbox-exec.')

    def run(*arguments: str) -> str:
        result = subprocess.run(
            ['/usr/bin/sandbox-exec', '-p', SANDBOX, str(tool), *arguments],
            capture_output=True, text=True, timeout=30,
            env={'PATH': '/usr/bin:/bin', 'DAE_LANG': 'en'},
        )
        if result.returncode:
            raise RuntimeError(f'DAE {arguments[0]} did not complete (exit {result.returncode}).')
        return result.stdout

    library_outputs: dict[str, str] = {}

    def body(library: str, function: str) -> str:
        if library not in library_outputs:
            library_outputs[library] = run('getlib', str(target), library)
        output = library_outputs[library]
        start = re.search(r'^dynamic ' + re.escape(function) + r'\(\) \{\n', output, re.M)
        if not start:
            raise RuntimeError(f'DAE did not recover {function}.')
        end = output.find('\n}', start.end())
        if end < 0:
            raise RuntimeError(f'DAE output is incomplete for {function}.')
        return output[start.start():end + 2]

    info = dict(
        line.split('\t', 1) for line in run('info', str(target)).splitlines()
        if '\t' in line
    )
    config = body('fizikal$helpers$config', 'Config_domain')
    base = re.search(r'"(https://api\.fizikal\.co\.il/app/v[0-9]+)"', config)
    if not base:
        raise RuntimeError('No complete Config.domain literal was recovered.')

    specs = [
        ('start_authentication', 'fizikal$providers$auth_provider',
         'AuthProvider_authentication', 'GET', '/login/Authentication'),
        ('verify_otp', 'fizikal$providers$auth_provider',
         'AuthProvider_verification', 'GET', '/login/Verification'),
        ('resend_verification', 'fizikal$providers$auth_provider',
         'AuthProvider_resendVerification', 'GET', '/login/Resending'),
        ('refresh_session', 'fizikal$api$api',
         'Api_refreshToken', 'POST', '/login/Token'),
        ('profile', 'fizikal$providers$auth_provider',
         'AuthProvider_getUserDetails', 'GET', '/customer/personalDetails/view'),
    ]
    routes = []
    for operation, library, function, method, path in specs:
        code = body(library, function)
        called = 'DioForNative_Object_DioMixin_get()' if method == 'GET' else 'post()'
        if called not in code or path not in code:
            raise RuntimeError(f'Required request evidence is absent for {function}.')
        query_names = list(dict.fromkeys(re.findall(r'[?&]([A-Za-z][A-Za-z0-9]*)=', code)))
        routes.append({
            'operation': operation, 'path': path, 'method': method,
            'query_parameter_names': query_names, 'function': function,
            'authority': 'static-decompilation', 'runtime_verified': False,
        })

    graph_queries = {
        'challenge_ui_callers': ('callers', 'RecaptchaDialog.show'),
        'failure_tracker_callers': ('callers', 'AuthProvider._trackFailedAttempt'),
        'failure_state_callers': ('callers', 'GlobalVerificationProvider.addFailedAttempt'),
        'attestation_configuration_callers': ('callers', 'Api.setCheckAppAttestation'),
        'verification_reset_callers': ('callers', 'GlobalVerificationProvider.resetAllAttempts'),
    }
    graph = {}
    for name, (command, function) in graph_queries.items():
        rows = []
        for line in run(command, str(target), function).splitlines():
            columns = line.split('\t')
            if len(columns) == 6 and columns[3] == '->':
                rows.append({
                    'site': columns[0], 'caller_entry': columns[1],
                    'caller': columns[2], 'callee_entry': columns[4], 'callee': columns[5],
                })
        graph[name] = rows

    languages = run('strings', str(target), '-f', '/login/languages')
    language_rows = [line.split('\t', 1) for line in languages.splitlines() if '\t' in line]
    if not any(row[1] == '/login/languages' for row in language_rows):
        raise RuntimeError('The exact decoded language path was not found.')

    interceptor = body('fizikal$api$api', 'Api_anon_closure_6')
    device = body('fizikal$api$api', 'Api_setDeviceId')
    ios_model = body('device_info_plus$src$model$ios_device_info', 'IosDeviceInfo_fromMap')
    startup = body('fizikal$main', 'anon_closure')
    non_auth = body('fizikal$api$api', 'Api_nonAuthPaths')
    activation = run('getmethod', str(target), 'FirebaseAppCheck.activate')
    provider_name = run('getmethod', str(target), 'getAppleProviderString')
    if 'FirebaseAppCheck_activate()' not in startup:
        raise RuntimeError('The Firebase App Check startup call was not recovered.')
    if 'AppleAppAttestProvider' not in activation or '"appAttest"' not in provider_name:
        raise RuntimeError('The Apple App Check provider was not identified.')
    if 'DeviceInfoPlugin_get_iosInfo()' not in device or '"identifierForVendor"' not in ios_model:
        raise RuntimeError('The device metadata source was not recovered.')
    header_names = [
        header for header in ('Version', 'Language', 'DeviceId', 'X-Firebase-AppCheck')
        if f'"{header}"' in interceptor
    ]
    if len(header_names) != 4:
        raise RuntimeError('Expected interceptor header observations are incomplete.')
    if '"Bearer "' not in interceptor:
        raise RuntimeError('The interceptor authorization scheme was not recovered.')
    pool_rows = run('pp', str(target), 'Authorization').splitlines()
    if not any(line.startswith('0xb440\t') and '"authorization"' in line for line in pool_rows):
        raise RuntimeError('The interceptor authorization header pool entry is missing.')

    return {
        'schema_version': 2,
        'analysis_kind': 'static-dart-snapshot-and-direct-calls',
        'target_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
        'tool': {
            'name': 'dae', 'version_output': run('version').strip(),
            'sha256': hashlib.sha256(tool.read_bytes()).hexdigest(),
            'source': 'https://github.com/ejfkdev/dae',
        },
        'snapshot_info': info,
        'decoded_api_base': base.group(1),
        'raw_ascii_api_candidate_is_authoritative': False,
        'decoded_language_path': '/login/languages',
        'request_candidates': routes,
        'direct_call_observations': graph,
        'transport_observations': {
            'authority': 'static-decompilation-and-value-flow-review',
            'interceptor_entry': '0x5f8b90',
            'header_names_seen': ['authorization', *header_names],
            'authorization_scheme_seen': 'Bearer',
            'device_metadata_api': 'DeviceInfoPlugin.iosInfo',
            'device_id_source_key': 'identifierForVendor',
            'device_mapping_review': 'fromMap stores identifierForVendor at 0x17; setDeviceId reads 0x17 and the interceptor reads that static value',
            'apple_attestation_provider_name': 'appAttest',
            'client_non_auth_path_fragments': re.findall(r'"(login/[^\"]+)"', non_auth),
            'server_enforcement_verified': False,
            'vendor_server_integration_status': 'not_confirmed',
        },
        'limitations': [
            'This is reconstructed pseudocode and metadata, not original source or observed server behavior.',
            'The matching SDK profile does not uniquely establish an SDK patch release.',
            'Direct-call coverage is partial; indirect calls remain unresolved.',
            'No app execution, authentication, OTP, or network request is performed by this script.',
            'A client-side challenge flow does not establish server-side enforcement or all challenge triggers.',
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dae', type=Path, required=True)
    parser.add_argument('--target', type=Path, default=DEFAULT_APP)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = inspect(args.dae, args.target)
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized)
        print(f"Wrote {args.output}; decoded API base: {result['decoded_api_base']}")
    else:
        print(serialized, end='')


if __name__ == '__main__':
    main()
