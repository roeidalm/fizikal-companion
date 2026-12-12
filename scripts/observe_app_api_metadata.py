#!/usr/bin/env python3
"""Read a bounded macOS app-log window and retain selected metadata only.

This never launches the app, sends requests, reads session storage, or retains
raw log messages. Process and installed app bytes must match before logs are read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import plistlib
import re
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

DEFAULT_APP = Path('/Applications/Holmes Place.app/Wrapper/Runner.app')
BUNDLE_ID = 'il.co.HolmesPlace.iPhoneApp'
ORIGIN = 'https://api.fizikal.co.il'
PATHS = {
    '/app/v1/login/languages': set(),
    '/app/v1/login/CompanyBranchInfo': {'companyId', 'branchId', 'OrganizationId'},
}
SAFE_FIELDS = {
    'success', 'data', 'exception', 'message', 'checkAppAttestation',
    'CheckAppAttestation', 'mainColor', 'androidMinimumVersion',
    'iosMinimumVersion', 'iosAppleId', 'id', 'culture', 'cultureName',
    'language', 'name', 'code',
}
URL_PATTERN = re.compile(r'https?://[^\s<>"\'\)\]}]+')
STATUS_PATTERN = re.compile(
    r'(?:status(?:Code)?["\']?\s*[:=]?\s*|HTTP/\d(?:\.\d)?\s+)([1-5][0-9]{2})', re.I
)
FLAG_PATTERN = re.compile(
    r'["\']?checkAppAttestation["\']?\s*[:=]\s*(true|false)', re.I
)


def project(rows: list, *, pid: int) -> dict:
    observations = []
    excluded = 0
    for row in rows:
        if not isinstance(row, dict):
            excluded += 1
            continue
        recorded_pid = row.get('processID', row.get('processIdentifier'))
        if recorded_pid is not None and str(recorded_pid) != str(pid):
            excluded += 1
            continue
        message = row.get('eventMessage', '')
        if not isinstance(message, str):
            excluded += 1
            continue
        endpoints = []
        for match in URL_PATTERN.finditer(message):
            try:
                url = urlsplit(match.group().rstrip(':,;.'))
                if url.scheme != 'https' or url.hostname != 'api.fizikal.co.il':
                    continue
                if url.port not in (None, 443) or url.path not in PATHS:
                    continue
                keys = sorted({
                    key for key, _ in parse_qsl(url.query, keep_blank_values=True)
                    if key in PATHS[url.path]
                })
            except ValueError:
                continue
            endpoint = {'origin': ORIGIN, 'path': url.path, 'query_keys': keys}
            if endpoint not in endpoints:
                endpoints.append(endpoint)
        if not endpoints:
            excluded += 1
            continue
        key_names = re.findall(r'[{,]\s*["\']?([A-Za-z][A-Za-z0-9]*)["\']?\s*:', message)
        timestamp = row.get('timestamp')
        if not isinstance(timestamp, str) or not re.fullmatch(r'[0-9TZ :.+-]{10,40}', timestamp):
            timestamp = None
        observations.append({
            'timestamp': timestamp,
            'endpoints': endpoints,
            'method_candidates': sorted(set(re.findall(r'\b(?:GET|POST|PUT|DELETE|PATCH|HEAD)\b', message))),
            'http_status_candidates': sorted({int(code) for code in STATUS_PATTERN.findall(message)}),
            'app_attestation_flag_values': sorted({value.lower() == 'true' for value in FLAG_PATTERN.findall(message)}),
            'response_field_names_seen': sorted(set(key_names) & SAFE_FIELDS),
        })
    return {
        'rows_examined': len(rows),
        'rows_excluded': excluded,
        'observations': observations,
        'raw_messages_retained': False,
        'query_values_retained': False,
        'credential_values_retained': False,
    }


def process_identity(pid: int, installed_app: Path) -> dict:
    executable = Path(subprocess.check_output(
        ['/bin/ps', '-p', str(pid), '-o', 'comm='], text=True, timeout=5
    ).strip())
    runtime_app = executable.parent
    runtime_info = plistlib.loads((runtime_app / 'Info.plist').read_bytes())
    installed_info = plistlib.loads((installed_app / 'Info.plist').read_bytes())
    if runtime_info.get('CFBundleIdentifier') != BUNDLE_ID or installed_info.get('CFBundleIdentifier') != BUNDLE_ID:
        raise RuntimeError('The selected process or installation does not match Holmes Place.')

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    installed_runner = digest(installed_app / installed_info['CFBundleExecutable'])
    runtime_runner = digest(executable)
    relative_code = 'Frameworks/App.framework/App'
    installed_code = digest(installed_app / relative_code)
    runtime_code = digest(runtime_app / relative_code)
    if installed_runner != runtime_runner or installed_code != runtime_code:
        raise RuntimeError('Runtime and installed app artifacts do not match.')
    return {
        'bundle_identifier': BUNDLE_ID,
        'version': runtime_info.get('CFBundleShortVersionString'),
        'runner_sha256': runtime_runner,
        'app_code_sha256': runtime_code,
        'matches_installed_artifacts': True,
    }


def observe(*, pid: int, installed_app: Path, start: str, end: str) -> dict:
    if pid <= 0:
        raise ValueError('A positive process ID is required.')
    duration = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    if not 0 < duration <= 60:
        raise ValueError('Select a log window longer than zero and at most 60 seconds.')
    identity = process_identity(pid, installed_app)
    result = subprocess.run(
        ['/usr/bin/log', 'show', '--start', start, '--end', end, '--style', 'json',
         '--info', '--predicate', f'processIdentifier == {pid}'],
        capture_output=True, text=True, timeout=25,
    )
    if result.returncode != 0:
        raise RuntimeError('The selected application log window could not be read.')
    if len(result.stdout.encode()) > 8 * 1024 * 1024:
        raise RuntimeError('The log window exceeds the metadata reader budget.')
    rows = json.loads(result.stdout)
    if not isinstance(rows, list):
        raise RuntimeError('Unexpected log output shape.')
    if process_identity(pid, installed_app) != identity:
        raise RuntimeError('The selected process changed during observation.')
    return {
        'schema_version': 1,
        'source': 'passive-macos-application-logs',
        'window': {'start': start, 'end': end, 'timezone': 'host-local'},
        'subject': identity,
        **project(rows, pid=pid),
        'limitations': [
            'These are application-reported diagnostics, not a wire capture.',
            'Coverage is limited to one process, time window and selected metadata paths.',
            'HTTP candidates and flag values are projected from log text, not a full parsed response.',
            'A startup flag does not establish authenticated endpoint enforcement or account permissions.',
            'Matching file digests are not an atomic operating-system process-image attestation.',
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--installed-app', type=Path, default=DEFAULT_APP)
    parser.add_argument('--start', required=True, help='Start in the host local time used by macOS log.')
    parser.add_argument('--end', required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    data = observe(pid=args.pid, installed_app=args.installed_app, start=args.start, end=args.end)
    serialized = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized)
        print(f'Wrote {args.output}; selected {len(data["observations"])} metadata records.')
    else:
        print(serialized, end='')


if __name__ == '__main__':
    main()
