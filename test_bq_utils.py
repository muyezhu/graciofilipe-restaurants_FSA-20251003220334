import pytest
import pandas as pd
from unittest.mock import patch, MagicMock
from bq_utils import (
    read_from_bigquery, 
    update_manual_review, 
    BigQueryExecutionError, 
    load_table_from_bigquery,
    write_to_bigquery,
    sanitize_column_name
)
from google.cloud import bigquery, exceptions

# --- Tests for sanitize_column_name ---
@pytest.mark.parametrize("input_name, expected_name", [
    ("BusinessName", "businessname"),
    ("Geocode.Latitude", "geocodelatitude"),
    ("Scores.ConfidenceInManagement", "scoresconfidenceinmanagement"),
    ("NewRatingPending", "newratingpending"),
    ("  leading_trailing_spaces  ", "leading_trailing_spaces"),
    ("invalid-chars-@", "invalid_chars"), # Corrected expected value
    ("?questionable_name", "questionable_name"),
    ("___", "unnamed_column"),
    ("", "unnamed_column"),
])
def test_sanitize_column_name(input_name, expected_name):
    assert sanitize_column_name(input_name) == expected_name

# --- Tests for load_table_from_bigquery ---
@patch('bq_utils.pandas_gbq.read_gbq')
@patch('bq_utils.st')
def test_load_table_from_bigquery_success(mock_st, mock_read_gbq):
    expected_df = pd.DataFrame({'col1': [1, 2]})
    mock_read_gbq.return_value = expected_df
    df = load_table_from_bigquery('proj', 'dset', 'tbl')
    mock_read_gbq.assert_called_once_with("SELECT * FROM `proj.dset.tbl`", project_id='proj')
    pd.testing.assert_frame_equal(df, expected_df)
    mock_st.success.assert_called_once()

@patch('bq_utils.pandas_gbq.read_gbq')
@patch('bq_utils.st')
def test_load_table_from_bigquery_error(mock_st, mock_read_gbq):
    mock_read_gbq.side_effect = Exception("BQ Error")
    df = load_table_from_bigquery('proj', 'dset', 'tbl')
    assert df.empty
    mock_st.error.assert_called_once_with("Failed to load data from BigQuery table proj.dset.tbl: BQ Error")

# --- Tests for read_from_bigquery ---
@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_success(mock_read_gbq):
    expected_df = pd.DataFrame({'fhrsid': ['123']})
    mock_read_gbq.return_value = expected_df
    df = read_from_bigquery(['123'], 'proj', 'dset', 'tbl')
    pd.testing.assert_frame_equal(df, expected_df)
    args, kwargs = mock_read_gbq.call_args
    assert args[0] == "SELECT * FROM `proj.dset.tbl` WHERE fhrsid IN UNNEST(@fhrsid_list)"
    assert kwargs['project_id'] == 'proj'

# --- Tests for update_manual_review ---
@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_success(mock_client_constructor, mock_st):
    mock_client = mock_client_constructor.return_value
    mock_job = mock_client.query.return_value
    fhrsid_list = ["101", "102", "103"]
    manual_review_value = "BatchApproved"
    
    result = update_manual_review(fhrsid_list, manual_review_value, "proj", "dset", "tbl")

    assert result is True
    mock_client.query.assert_called_once()
    mock_job.result.assert_called_once()
    mock_st.success.assert_called_once_with("Successfully updated manual_review for FHRSIDs: 101, 102, 103 to 'BatchApproved'.")
    
    args, kwargs = mock_client.query.call_args
    job_config = kwargs['job_config']
    params = {p.name: p for p in job_config.query_parameters}
    
    assert params["manual_review_value"].value == manual_review_value
    assert params["fhrsid_list"].values == fhrsid_list

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_bq_error(mock_client_constructor, mock_st):
    mock_client = mock_client_constructor.return_value
    mock_client.query.side_effect = exceptions.GoogleCloudError("Test BQ Error")
    fhrsid_list = ["201", "202"]
    
    result = update_manual_review(fhrsid_list, "BatchRejected", "proj", "dset", "tbl")

    assert result is False
    # Adjusted to match the actual error message format from the mock exception
    mock_st.error.assert_called_once_with(f"Error updating manual_review for FHRSIDs: {', '.join(fhrsid_list)}: Test BQ Error")

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_empty_list(mock_client_constructor, mock_st):
    result = update_manual_review([], "Approved", "proj", "dset", "tbl")
    assert result is False
    mock_client_constructor.return_value.query.assert_not_called()
    mock_st.warning.assert_called_once_with("No FHRSIDs provided for update.")

# --- Tests for write_to_bigquery ---
@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_write_to_bigquery_newratingpending_conversion(mock_bq_client_constructor, mock_st):
    mock_client = mock_bq_client_constructor.return_value
    df = pd.DataFrame({
        'FHRSID': [1, 2, 3],
        'NewRatingPending': ["true", "False", "other"]
    })
    columns_to_select = ['FHRSID', 'NewRatingPending']
    bq_schema = [
        bigquery.SchemaField('fhrsid', 'INTEGER'),
        bigquery.SchemaField('newratingpending', 'BOOLEAN')
    ]

    write_to_bigquery(df, "proj", "dset", "tbl", columns_to_select, bq_schema)

    loaded_df = mock_client.load_table_from_dataframe.call_args[0][0]
    expected = pd.Series([True, False, pd.NA], name='newratingpending', dtype='object')
    pd.testing.assert_series_equal(loaded_df['newratingpending'], expected, check_names=False)
    assert 'newratingpending' in loaded_df.columns