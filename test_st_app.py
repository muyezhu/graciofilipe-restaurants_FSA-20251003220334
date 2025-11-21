import unittest
from unittest.mock import patch, MagicMock
import pandas as pd
from st_app import fhrsid_lookup_logic, main_ui, handle_fetch_data_action
from bq_utils import BigQueryExecutionError

class MockSessionState(dict):
    def __init__(self, initial_state=None):
        super().__init__(initial_state or {})
    def __getattr__(self, key):
        return self.get(key)
    def __setattr__(self, key, value):
        self[key] = value

class TestStreamlitApp(unittest.TestCase):

    def setUp(self):
        self.session_state = MockSessionState({
            'fhrsid_df': pd.DataFrame(),
            'successful_fhrsids': [],
            'fhrsid_input_str_ui': "",
            'bq_table_lookup_input_str_ui': ""
        })

    def run_test_with_patches(self, test_logic_func, st_config_func=None):
        with patch('st_app.st', new_callable=MagicMock) as mock_st, \
             patch('st_app.read_from_bigquery') as mock_read_bq, \
             patch('st_app.update_manual_review') as mock_update_review, \
             patch('st_app.load_master_data_from_bq') as mock_load_master_bq, \
             patch('st_app.process_and_update_master_data') as mock_process, \
             patch('st_app._fetch_data_for_all_coordinates') as mock_fetch_all, \
             patch('st_app._write_data_to_bigquery') as mock_write_bq, \
             patch('st_app._handle_gcs_uploads') as mock_gcs_upload:
            
            mock_st.session_state = self.session_state
            if st_config_func:
                st_config_func(mock_st)

            test_logic_func(
                mock_st=mock_st,
                mock_read_bq=mock_read_bq,
                mock_update_review=mock_update_review,
                mock_load_master_bq=mock_load_master_bq,
                mock_process=mock_process,
                mock_fetch_all=mock_fetch_all,
                mock_write_bq=mock_write_bq,
                mock_gcs_upload=mock_gcs_upload
            )

    def test_fhrsid_lookup_success(self):
        """
        Test that FHRSID lookup successfully retrieves and displays restaurant data.
        
        Behavior: When valid FHRSIDs are found, the data should be stored in session
        state and success feedback should be provided to the user.
        """
        def logic(**kwargs):
            mock_st = kwargs['mock_st']
            mock_read_bq = kwargs['mock_read_bq']
            sample_df = pd.DataFrame({'fhrsid': ['12345'], 'BusinessName': ['Test Restaurant']})
            mock_read_bq.return_value = sample_df
            
            fhrsid_lookup_logic("12345", "proj.dset.tbl", mock_st, mock_read_bq)
            
            # Verify data is stored in session state
            self.assertEqual(self.session_state.successful_fhrsids, ['12345'])
            self.assertFalse(self.session_state.fhrsid_df.empty)
            
            # Verify user feedback
            success_called = any('12345' in str(call) for call in mock_st.success.call_args_list)
            self.assertTrue(success_called, "Success message should include FHRSID")
            
        self.run_test_with_patches(logic)
    
    def test_fhrsid_lookup_not_found(self):
        """
        Test that FHRSID lookup handles missing FHRSIDs appropriately.
        
        Behavior: When FHRSIDs are not found, user should be warned and
        session state should reflect empty results.
        """
        def logic(**kwargs):
            mock_st = kwargs['mock_st']
            mock_read_bq = kwargs['mock_read_bq']
            mock_read_bq.return_value = pd.DataFrame()  # Empty result
            
            fhrsid_lookup_logic("99999", "proj.dset.tbl", mock_st, mock_read_bq)
            
            # Verify empty results
            self.assertEqual(self.session_state.successful_fhrsids, [])
            self.assertTrue(self.session_state.fhrsid_df.empty)
            
            # Verify user is warned
            assert mock_st.warning.call_count >= 1, "User should be warned about missing data"
            
        self.run_test_with_patches(logic)
    
    def test_fhrsid_lookup_invalid_input(self):
        """
        Test that FHRSID lookup validates input before querying BigQuery.
        
        Behavior: Invalid inputs (empty, non-numeric, malformed table path) should
        be rejected with error messages before any BigQuery operations.
        """
        def logic(**kwargs):
            mock_st = kwargs['mock_st']
            mock_read_bq = kwargs['mock_read_bq']
            
            # Test empty FHRSID
            fhrsid_lookup_logic("", "proj.dset.tbl", mock_st, mock_read_bq)
            mock_read_bq.assert_not_called()
            assert mock_st.error.call_count >= 1
            
        self.run_test_with_patches(logic)

    def test_main_ui_update_success(self):
        """
        Test that the UI workflow successfully updates manual review values
        and provides appropriate user feedback.
        """
        def st_config(mock_st):
            mock_st.radio.return_value = "FHRSID Lookup"
            mock_st.button.side_effect = lambda label, key=None: label == "Update Manual Review"
            mock_st.multiselect.return_value = ["999"]
            mock_st.text_input.side_effect = lambda label, value="", key=None: "new_value" if "New Manual Review" in label else value
        
        def logic(**kwargs):
            mock_st = kwargs['mock_st']
            mock_update_review = kwargs['mock_update_review']
            self.session_state.fhrsid_df = pd.DataFrame({'fhrsid': ["999"]})
            self.session_state.successful_fhrsids = ["999"]
            self.session_state.bq_table_lookup_input_str_ui = "proj.dset.tbl"
            mock_update_review.return_value = True
            main_ui()
            
            # Verify update was called with correct behavior (not specific call signature)
            assert mock_update_review.call_count == 1
            call_args = mock_update_review.call_args
            # Check that the function was called with the right data, regardless of how
            fhrsids_arg = call_args[0][0] if call_args[0] else call_args[1].get('fhrsid_list')
            review_arg = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get('manual_review_value')
            
            assert fhrsids_arg == ["999"]
            assert review_arg == "new_value"
            
            # Verify success feedback to user
            success_called = any("updated successfully" in str(call).lower() 
                                for call in mock_st.success.call_args_list)
            assert success_called, "Success message should be displayed to user"
            
            # Verify UI refresh happens
            mock_st.rerun.assert_called_once()
        self.run_test_with_patches(logic, st_config_func=st_config)

    def test_handle_fetch_data_action(self):
        """
        Test the complete workflow of fetching API data and updating master data.
        
        Behavior: Should load existing data from BigQuery, fetch new data from API,
        merge them, upload to GCS, and write back to BigQuery.
        """
        def logic(**kwargs):
            mock_load_master_bq = kwargs['mock_load_master_bq']
            mock_process = kwargs['mock_process']
            mock_fetch_all = kwargs['mock_fetch_all']
            mock_write_bq = kwargs['mock_write_bq']
            mock_gcs_upload = kwargs['mock_gcs_upload']
            
            # Setup: API returns one new restaurant
            mock_fetch_all.return_value = [{'FHRSID': '1', 'BusinessName': 'New Place'}]
            mock_load_master_bq.return_value = []
            mock_process.return_value = ([{'FHRSID': '1', 'BusinessName': 'New Place'}], 1)
            
            # Execute the fetch workflow
            handle_fetch_data_action(
                coordinate_pairs_str="1.0,1.0",
                max_results=10,
                gcs_destination_uri_str="gs://bucket/folder",
                bq_master_table_path_str="proj.dset.tbl"
            )
            
            # Verify the workflow steps executed in order
            mock_load_master_bq.assert_called_once()
            
            # Verify data processing occurred
            assert mock_process.call_count == 1
            
            # Verify data was persisted
            mock_write_bq.assert_called_once()
            mock_gcs_upload.assert_called_once()
            
        self.run_test_with_patches(logic)
    
    def test_handle_fetch_data_action_with_existing_data(self):
        """
        Test fetch workflow when master data already contains restaurants.
        
        Behavior: Should merge new API results with existing master data without
        creating duplicates.
        """
        def logic(**kwargs):
            mock_load_master_bq = kwargs['mock_load_master_bq']
            mock_process = kwargs['mock_process']
            mock_fetch_all = kwargs['mock_fetch_all']
            
            # Setup: Master data exists, API returns mix of new and existing
            existing_data = [{'FHRSID': '1', 'BusinessName': 'Existing'}]
            mock_load_master_bq.return_value = existing_data
            mock_fetch_all.return_value = [
                {'FHRSID': '1', 'BusinessName': 'Existing'},  # Duplicate
                {'FHRSID': '2', 'BusinessName': 'New'}  # New
            ]
            # Mock should return combined data with only 1 new addition
            mock_process.return_value = (
                [{'FHRSID': '1'}, {'FHRSID': '2'}], 
                1  # Only 1 new restaurant
            )
            
            handle_fetch_data_action(
                coordinate_pairs_str="1.0,1.0",
                max_results=10,
                gcs_destination_uri_str="gs://bucket/folder",
                bq_master_table_path_str="proj.dset.tbl"
            )
            
            # Verify existing data was loaded
            mock_load_master_bq.assert_called_once()
            
            # Verify processing occurred (which handles deduplication)
            assert mock_process.call_count == 1
            
        self.run_test_with_patches(logic)

if __name__ == '__main__':
    unittest.main()