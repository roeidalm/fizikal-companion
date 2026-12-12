from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / 'scripts/observe_app_api_metadata.py'
SPEC = importlib.util.spec_from_file_location('app_metadata_reader', SCRIPT)
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


class MetadataProjectionTests(unittest.TestCase):
    def test_credentials_identifiers_and_query_values_never_reach_the_report(self):
        raw = (
            'Response GET https://api.fizikal.co.il/app/v1/login/CompanyBranchInfo'
            '?companyId=PRIVATE_COMPANY&branchId=PRIVATE_BRANCH&OrganizationId=PRIVATE_ORG'
            '&accessToken=PRIVATE_QUERY_TOKEN statusCode: 200 '
            '{success: true, data: {checkAppAttestation: false, '
            'name: PRIVATE_PERSON, authorization: Bearer PRIVATE_BEARER, '
            'DeviceId: PRIVATE_DEVICE, phone: PRIVATE_PHONE}}'
        )
        report = reader.project([{'eventMessage': raw, 'processID': 7}], pid=7)
        self.assertNotIn('PRIVATE_', json.dumps(report))
        observed = report['observations'][0]
        self.assertEqual(observed['http_status_candidates'], [200])
        self.assertEqual(observed['app_attestation_flag_values'], [False])
        self.assertEqual(observed['endpoints'][0]['query_keys'], ['OrganizationId', 'branchId', 'companyId'])

    def test_unrelated_origins_and_private_account_paths_are_excluded(self):
        rows = [{'eventMessage': message} for message in [
            'GET https://example.com/login/languages statusCode: 200',
            'GET https://api.fizikal.co.il/app/v1/customer/personalDetails/view statusCode: 200',
            'GET https://api.fizikal.co.il.attacker.example/app/v1/login/languages statusCode: 200',
        ]]
        self.assertEqual(reader.project(rows, pid=7)['observations'], [])

    def test_log_punctuation_is_not_part_of_the_language_endpoint(self):
        report = reader.project([{
            'timestamp': '2026-12-11 16:20:46.962453+0200',
            'eventMessage': 'Response GET https://api.fizikal.co.il/app/v1/login/languages: statusCode: 200',
        }], pid=7)
        observed = report['observations'][0]
        self.assertEqual(observed['endpoints'][0]['path'], '/app/v1/login/languages')
        self.assertEqual(observed['app_attestation_flag_values'], [])

    def test_another_process_is_not_attributed_to_the_selected_app(self):
        report = reader.project([{
            'processID': 8,
            'eventMessage': 'GET https://api.fizikal.co.il/app/v1/login/languages statusCode: 200',
        }], pid=7)
        self.assertEqual(report['observations'], [])

    def test_an_error_status_is_preserved_without_claiming_success(self):
        report = reader.project([{
            'eventMessage': 'GET https://api.fizikal.co.il/app/v1/login/languages statusCode: 403',
        }], pid=7)
        self.assertEqual(report['observations'][0]['http_status_candidates'], [403])

    def test_invalid_log_rows_are_counted_as_excluded(self):
        report = reader.project([None, {'eventMessage': None}], pid=7)
        self.assertEqual(report['rows_excluded'], 2)


if __name__ == '__main__':
    unittest.main()
