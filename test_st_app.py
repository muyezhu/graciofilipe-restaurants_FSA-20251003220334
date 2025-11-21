import unittest
from unittest.mock import patch, MagicMock
import pandas as pd

# Import functions from st_app.py
from st_app import fhrsid_lookup_logic, main_ui
from bq_utils import BigQueryExecutionError

# Helper class to simulate streamlit.SessionState
class MockSessionState(dict):
    def __getattr__(self, key):
        return self.get(key)
    
    def __setattr__(self, key, value):
        self[key] = value

class TestFhrsidLookupAndUpdateWorkflow(unittest.TestCase):

    def setUp(self):
        # Fresh session state for each test
        self.session_state = MockSessionState({
            'fhrsid_df': None,
            'successful_fhrsids': [],
            'fhrsid_input_str_ui': "",
            'bq_table_lookup_input_str_ui': ""
        })

    def _run_test_with_patches(self, test_logic_func, mock_st_extras=None):
        with patch('st_app.st', autospec=True) as mock_st_global, \
             patch('st_app.read_from_bigquery') as mock_read_from_bq, \
             patch('st_app.update_manual_review') as mock_update_review:
            
            mock_st_global.session_state = self.session_state

            if mock_st_extras:
                mock_st_extras(mock_st_global)

            test_logic_func(mock_st_global, mock_read_from_bq, mock_update_review)

    def test_fhrsid_lookup_populates_session_state_on_success(self):
        sample_fhrsid = "12345"
        sample_df = pd.DataFrame({'fhrsid': [sample_fhrsid], 'data': ['test']})
        
        def logic(mock_st, mock_read_from_bq, _):
            mock_read_from_bq.return_value = sample_df

            fhrsid_lookup_logic(sample_fhrsid, "proj.dset.tbl", mock_st, mock_read_from_bq)

            self.assertIsNotNone(self.session_state.fhrsid_df)
            self.assertEqual(self.session_state.fhrsid_df['fhrsid'].iloc[0], sample_fhrsid)
            self.assertEqual(self.session_state.successful_fhrsids, [sample_fhrsid])
            mock_st.success.assert_called_with(f"Data found for FHRSIDs: {sample_fhrsid}")

        self._run_test_with_patches(logic)

    def test_fhrsid_lookup_clears_session_state_on_failure(self):
        def logic(mock_st, mock_read_from_bq, _):
            mock_read_from_bq.return_value = None
            self.session_state.fhrsid_df = pd.DataFrame({'fhrsid': ["old"]})
            self.session_state.successful_fhrsids = ["old"]

            fhrsid_lookup_logic("123", "proj.dset.tbl", mock_st, mock_read_from_bq)

            self.assertIsNone(self.session_state.fhrsid_df)
            self.assertEqual(self.session_state.successful_fhrsids, [])
            mock_st.warning.assert_called_with("No data found for the provided FHRSIDs: 123 in proj.dset.tbl.")
        
        self._run_test_with_patches(logic)

    def test_fhrsid_lookup_handles_bq_error(self):
        def logic(mock_st, mock_read_from_bq, _):
            mock_read_from_bq.side_effect = BigQueryExecutionError("BigQuery exploded")

            fhrsid_lookup_logic("123", "proj.dset.tbl", mock_st, mock_read_from_bq)

            self.assertIsNone(self.session_state.fhrsid_df)
            self.assertEqual(self.session_state.successful_fhrsids, [])
            mock_st.error.assert_called_with("An error occurred during BigQuery lookup: BigQuery exploded")

        self._run_test_with_patches(logic)

    def test_main_ui_update_workflow_success_single_fhrsid(self):
        fhrsid = "999"
        bq_path = "proj.dset.tbl"
        new_review_value = "Looks good"
        
        self.session_state.fhrsid_df = pd.DataFrame({'fhrsid': [fhrsid], 'manual_review': ['old_value']})
        self.session_state.successful_fhrsids = [fhrsid]
        self.session_state.fhrsid_input_str_ui = fhrsid
        self.session_state.bq_table_lookup_input_str_ui = bq_path

        def mock_st_config(mock_st):
            mock_st.radio.return_value = "FHRSID Lookup"
            mock_st.button.side_effect = lambda label, key=None: "Update Manual Review" in label
            mock_st.text_input.side_effect = lambda label, value=None, key=None: {
                "Enter FHRSIDs (colon-separated):": fhrsid,
                "Enter BigQuery Table Path for Lookup (project.dataset.table):": bq_path
            }.get(label, new_review_value)
            mock_st.multiselect.return_value = [fhrsid]

        def logic(mock_st, mock_read_from_bq, mock_update_review):
            mock_update_review.return_value = True
            refreshed_df = pd.DataFrame({'fhrsid': [fhrsid], 'manual_review': [new_review_value]})
            mock_read_from_bq.return_value = refreshed_df

            main_ui()

            mock_update_review.assert_called_once_with(
                fhrsid_list=[fhrsid],
                manual_review_value=new_review_value,
                project_id="proj",
                dataset_id="dset",
                table_id="tbl"
            )
            mock_read_from_bq.assert_called_with([fhrsid], "proj", "dset", "tbl")
            mock_st.success.assert_any_call(f"Manual review updated for FHRSIDs: {fhrsid}. Refreshing data...")
            mock_st.rerun.assert_called_once()
            self.assertEqual(self.session_state.fhrsid_df['manual_review'].iloc[0], new_review_value)

        self._run_test_with_patches(logic, mock_st_config)

    def test_main_ui_update_workflow_update_fails(self):
        fhrsid = "1001"
        bq_path = "proj.dset.tbl"
        new_review_value = "This will fail"

        self.session_state.fhrsid_df = pd.DataFrame({'fhrsid': [fhrsid], 'manual_review': ['initial_state']})
        self.session_state.successful_fhrsids = [fhrsid]
        self.session_state.fhrsid_input_str_ui = fhrsid
        self.session_state.bq_table_lookup_input_str_ui = bq_path

        def mock_st_config(mock_st):
            mock_st.radio.return_value = "FHRSID Lookup"
            mock_st.button.side_effect = lambda label, key=None: "Update Manual Review" in label
            mock_st.text_input.side_effect = lambda label, value=None, key=None: {
                "Enter FHRSIDs (colon-separated):": fhrsid,
                "Enter BigQuery Table Path for Lookup (project.dataset.table):": bq_path
            }.get(label, new_review_value)
            mock_st.multiselect.return_value = [fhrsid]

        def logic(mock_st, mock_read_from_bq, mock_update_review):
            mock_update_review.return_value = False
            initial_read_call_count = mock_read_from_bq.call_count

            main_ui()

            mock_update_review.assert_called_once_with(
                fhrsid_list=[fhrsid],
                manual_review_value=new_review_value,
                project_id="proj",
                dataset_id="dset",
                table_id="tbl"
            )
            self.assertEqual(mock_read_from_bq.call_count, initial_read_call_count)
            mock_st.rerun.assert_not_called()

        self._run_test_with_patches(logic, mock_st_config)

if __name__ == '__main__':
    unittest.main(argv=['first-arg-is-ignored'], exit=False)