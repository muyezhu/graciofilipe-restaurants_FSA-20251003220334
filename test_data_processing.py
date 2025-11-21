import unittest
from unittest.mock import patch
from data_processing import process_and_update_master_data, load_json_from_local_file_path
from bq_utils import ORIGINAL_COLUMNS_TO_KEEP
from datetime import datetime
import json

# --- Tests for load_json_from_local_file_path ---
class TestLoadJsonFromLocalFilePath(unittest.TestCase):
    @patch('data_processing.open', new_callable=unittest.mock.mock_open, read_data='{"key": "value"}')
    @patch('data_processing.json.load')
    @patch('data_processing.st')
    def test_load_json_success(self, mock_st, mock_json_load, mock_file_open):
        mock_json_load.return_value = {"key": "value"}
        result = load_json_from_local_file_path("dummy_path.json")
        self.assertEqual(result, {"key": "value"})
        mock_file_open.assert_called_once_with("dummy_path.json", 'r')
        mock_json_load.assert_called_once()
        mock_st.error.assert_not_called()

    @patch('data_processing.open', side_effect=FileNotFoundError("File not found"))
    @patch('data_processing.st')
    def test_load_json_file_not_found(self, mock_st, mock_file_open):
        result = load_json_from_local_file_path("non_existent.json")
        self.assertIsNone(result)
        mock_st.error.assert_called_once_with("Error: Local file not found at non_existent.json")

    @patch('data_processing.open', new_callable=unittest.mock.mock_open, read_data='invalid json')
    @patch('data_processing.json.load', side_effect=json.JSONDecodeError("Error decoding", "doc", 0))
    @patch('data_processing.st')
    def test_load_json_decode_error(self, mock_st, mock_json_load, mock_file_open):
        result = load_json_from_local_file_path("invalid_format.json")
        self.assertIsNone(result)
        mock_st.error.assert_called_once()

    @patch('data_processing.open', side_effect=Exception("Some other error"))
    @patch('data_processing.st')
    def test_load_json_other_exception(self, mock_st, mock_file_open):
        result = load_json_from_local_file_path("other_error.json")
        self.assertIsNone(result)
        mock_st.error.assert_called_once_with("Error reading local file other_error.json: Some other error")


# --- Tests for process_and_update_master_data (Refactored) ---
class TestProcessAndUpdateMasterData(unittest.TestCase):
    @patch('data_processing.st')
    def test_no_new_restaurants(self, mock_st):
        existing_fhrsid_set = {'1'}
        api_data = {'FHRSEstablishment': {'EstablishmentCollection': {'EstablishmentDetail': [{'FHRSID': 1, 'name': 'A'}]}}}
        new_restaurants = process_and_update_master_data(api_data, existing_fhrsid_set)
        self.assertEqual(len(new_restaurants), 0)
        mock_st.info.assert_called_once_with("Processed API response. No new restaurant records identified.")

    @patch('data_processing.datetime')
    @patch('data_processing.st')
    def test_add_new_restaurants_and_fields_initialization(self, mock_st, mock_datetime):
        mock_datetime_str = "2023-10-26"
        mock_datetime.now.return_value.strftime.return_value = mock_datetime_str
        existing_fhrsid_set = {'1'}

        api_data = {'FHRSEstablishment': {'EstablishmentCollection': {'EstablishmentDetail': [
            {'FHRSID': 1, 'BusinessName': 'A_updated', 'RatingValue': "Awful"},
            {'FHRSID': 2, 'BusinessName': 'Cafe Terra', 'RatingValue': '5', 'AddressLine1': '123 Main St', 'PostCode': 'AB1 2CD', 'LocalAuthorityName': 'Test Council', 'NewRatingPending': 'false'},
            {'FHRSID': 3, 'BusinessName': 'Pizza Place', 'RatingValue': '4', 'NewRatingPending': 'True'}
        ]}}}

        new_restaurants = process_and_update_master_data(api_data, existing_fhrsid_set)

        self.assertEqual(len(new_restaurants), 2)
        new_fhrsids = {r['FHRSID'] for r in new_restaurants}
        self.assertEqual(new_fhrsids, {'2', '3'})

        for r_new in new_restaurants:
            self.assertEqual(set(r_new.keys()), set(ORIGINAL_COLUMNS_TO_KEEP))
            self.assertEqual(r_new['first_seen'], mock_datetime_str)
            self.assertEqual(r_new['manual_review'], "not reviewed")
            self.assertIsNone(r_new.get('gemini_insights'))

    @patch('data_processing.st')
    def test_empty_existing_set_all_api_items_are_new(self, mock_st):
        existing_fhrsid_set = set()
        api_restaurant = {'FHRSID': "1", 'BusinessName': 'Solo Cafe', 'ExtraField': 'This will be dropped'}
        api_data = {'FHRSEstablishment': {'EstablishmentCollection': {'EstablishmentDetail': [api_restaurant]}}}

        with patch('data_processing.datetime') as mock_dt:
            mock_dt.now.return_value.strftime.return_value = "mock_date"
            new_restaurants = process_and_update_master_data(api_data, existing_fhrsid_set)

        self.assertEqual(len(new_restaurants), 1)
        r_new = new_restaurants[0]
        self.assertEqual(r_new['FHRSID'], "1")
        self.assertEqual(r_new['BusinessName'], 'Solo Cafe')
        self.assertNotIn('ExtraField', r_new)

    @patch('data_processing.st')
    def test_empty_api_data_detail(self, mock_st):
        existing_fhrsid_set = {'1'}
        api_data = {'FHRSEstablishment': {'EstablishmentCollection': {'EstablishmentDetail': []}}}
        new_restaurants = process_and_update_master_data(api_data, existing_fhrsid_set)
        self.assertEqual(len(new_restaurants), 0)
        mock_st.info.assert_any_call("API response contained no establishments in 'EstablishmentDetail'.")

    @patch('data_processing.st')
    def test_api_data_establishment_detail_is_none(self, mock_st):
        existing_fhrsid_set = {'1'}
        api_data = {'FHRSEstablishment': {'EstablishmentCollection': {'EstablishmentDetail': None}}}
        new_restaurants = process_and_update_master_data(api_data, existing_fhrsid_set)
        self.assertEqual(len(new_restaurants), 0)
        mock_st.warning.assert_called_once_with("No 'EstablishmentDetail' found in API response or it was None. No new establishments from API to process.")

    @patch('data_processing.st')
    def test_fhrsid_is_string_after_processing(self, mock_st):
        existing_fhrsid_set = set()
        api_data = {'FHRSEstablishment': {'EstablishmentCollection': {'EstablishmentDetail': [
            {'FHRSID': 123, 'BusinessName': 'Testaurant Int'},
            {'FHRSID': "456", 'BusinessName': 'Testaurant Str'}
        ]}}}

        with patch('data_processing.datetime'):
            new_restaurants = process_and_update_master_data(api_data, existing_fhrsid_set)

        self.assertEqual(len(new_restaurants), 2)
        for r_new in new_restaurants:
            self.assertIsInstance(r_new['FHRSID'], str)
        fhrsids = {r['FHRSID'] for r in new_restaurants}
        self.assertEqual(fhrsids, {"123", "456"})
             
    @patch('data_processing.st')
    def test_duplicates_in_api_payload_are_deduped(self, mock_st):
        # Two entries with the same FHRSID, one int and one str, plus a different FHRSID
        existing_fhrsid_set = set()
        api_data = {
            'FHRSEstablishment': {
                'EstablishmentCollection': {
                    'EstablishmentDetail': [
                        {'FHRSID': 7, 'BusinessName': 'A'},
                        {'FHRSID': 7, 'BusinessName': 'A duplicate'},
                        {'FHRSID': 8, 'BusinessName': 'B'},
                    ]
                }
            }
        }

        # Freeze "today" for deterministic first_seen
        with patch('data_processing.datetime') as mock_dt:
            mock_dt.now.return_value.strftime.return_value = "2025-10-07"
            new_rows = process_and_update_master_data(api_data, existing_fhrsid_set)

        # Expect one row per unique FHRSID
        self.assertEqual(len(new_rows), 2)
        fhrsids = [r['FHRSID'] for r in new_rows]
        self.assertEqual(fhrsids.count('7'), 1)
        self.assertEqual(fhrsids.count('8'), 1)

        # Sanity checks on fields
        for r in new_rows:
            self.assertEqual(set(r.keys()), set(ORIGINAL_COLUMNS_TO_KEEP))
            self.assertIsInstance(r['FHRSID'], str)
            self.assertEqual(r['first_seen'], "2025-10-07")
            self.assertEqual(r['manual_review'], "not reviewed")

    @patch('data_processing.st')
    def test_numeric_equivalent_fhrsids_are_treated_the_same(self, mock_st):
        # 102 (int) and "102.0" (float-like string) should be considered the same ID
        existing_fhrsid_set = set()
        api_data = {
            'FHRSEstablishment': {
                'EstablishmentCollection': {
                    'EstablishmentDetail': [
                        {'FHRSID': 102, 'BusinessName': 'Cafe 102'},
                        {'FHRSID': 102.0, 'BusinessName': 'Cafe 102 Duplicate'},
                        {'FHRSID': '103', 'BusinessName': 'Next Door'},
                    ]
                }
            }
        }

        # Freeze today's date for deterministic first_seen
        with patch('data_processing.datetime') as mock_dt:
            mock_dt.now.return_value.strftime.return_value = "2025-10-07"
            new_rows = process_and_update_master_data(api_data, existing_fhrsid_set)

        # Expect one row for 102/102.0 plus the distinct 103
        self.assertEqual(
            len(new_rows),
            2,
            "Numeric-equivalent FHRSIDs should be deduped into a single row",
        )

        # Canonicalize expectation to the integer-like string "102"
        fhrsids = sorted(r['FHRSID'] for r in new_rows)
        self.assertIn('102', fhrsids, "Canonical FHRSID should be '102' not '102.0'")
        self.assertIn('103', fhrsids)

        # Sanity checks on fields
        for r in new_rows:
            self.assertEqual(set(r.keys()), set(ORIGINAL_COLUMNS_TO_KEEP))
            self.assertIsInstance(r['FHRSID'], str)
            self.assertEqual(r['first_seen'], "2025-10-07")
            self.assertEqual(r['manual_review'], "not reviewed")


if __name__ == '__main__':
    unittest.main()
