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
        def logic(**kwargs):
            mock_st = kwargs['mock_st']
            mock_read_bq = kwargs['mock_read_bq']
            sample_df = pd.DataFrame({'fhrsid': ['12345']})
            mock_read_bq.return_value = sample_df
            fhrsid_lookup_logic("12345", "proj.dset.tbl", mock_st, mock_read_bq)
            self.assertEqual(self.session_state.successful_fhrsids, ['12345'])
            mock_st.success.assert_called_with("Data found for FHRSIDs: 12345")
        self.run_test_with_patches(logic)

    def test_main_ui_update_success(self):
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
            mock_update_review.assert_called_once_with(
                fhrsid_list=["999"],
                manual_review_value="new_value",
                project_id="proj",
                dataset_id="dset",
                table_id="tbl"
            )
            mock_st.success.assert_called_with("Manual review updated successfully.")
            mock_st.rerun.assert_called_once()
        self.run_test_with_patches(logic, st_config_func=st_config)

    def test_handle_fetch_data_action(self):
        def logic(**kwargs):
            mock_load_master_bq = kwargs['mock_load_master_bq']
            mock_process = kwargs['mock_process']
            mock_fetch_all = kwargs['mock_fetch_all']
            mock_write_bq = kwargs['mock_write_bq']
            mock_gcs_upload = kwargs['mock_gcs_upload']
            
            mock_fetch_all.return_value = [{'FHRSID': '1'}]
            mock_load_master_bq.return_value = []
            mock_process.return_value = ([{'FHRSID': '1'}], 1)
            
            handle_fetch_data_action(
                coordinate_pairs_str="1.0,1.0",
                max_results=10,
                gcs_destination_uri_str="gs://bucket/folder",
                bq_master_table_path_str="proj.dset.tbl"
            )
            mock_load_master_bq.assert_called_once_with("proj", "dset", "tbl")
            mock_process.assert_called_once()
            mock_write_bq.assert_called_once()
            mock_gcs_upload.assert_called_once()
        self.run_test_with_patches(logic)

if __name__ == '__main__':
    unittest.main()