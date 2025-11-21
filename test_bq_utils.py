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
    ("invalid-chars-@", "invalid_chars"),
    ("?questionable_name", "questionable_name"),
    ("___", "unnamed_column"),
    ("", "unnamed_column"),
])
def test_sanitize_column_name(input_name, expected_name):
    """
    Test that column names are sanitized to valid BigQuery column format.
    Should convert to lowercase, remove special characters, and handle edge cases.
    """
    assert sanitize_column_name(input_name) == expected_name

# --- Tests for load_table_from_bigquery ---
@patch('bq_utils.pandas_gbq.read_gbq')
@patch('bq_utils.st')
def test_load_table_from_bigquery_success(mock_st, mock_read_gbq):
    """
    Test that load_table_from_bigquery successfully retrieves data from BigQuery
    and returns it as a pandas DataFrame.
    """
    expected_df = pd.DataFrame({'col1': [1, 2], 'col2': ['a', 'b']})
    mock_read_gbq.return_value = expected_df
    
    df = load_table_from_bigquery('proj', 'dset', 'tbl')
    
    # Verify correct data is returned
    pd.testing.assert_frame_equal(df, expected_df)
    
    # Verify success feedback is provided
    assert mock_st.success.call_count == 1
    success_msg = mock_st.success.call_args[0][0]
    assert '2' in success_msg  # Should mention row count

@patch('bq_utils.pandas_gbq.read_gbq')
@patch('bq_utils.st')
def test_load_table_from_bigquery_error(mock_st, mock_read_gbq):
    """
    Test that load_table_from_bigquery handles errors gracefully by returning
    an empty DataFrame and displaying an error message.
    """
    mock_read_gbq.side_effect = Exception("BQ Error")
    
    df = load_table_from_bigquery('proj', 'dset', 'tbl')
    
    # Verify graceful degradation: empty DataFrame, not crash
    assert df.empty
    assert isinstance(df, pd.DataFrame)
    
    # Verify error is communicated to user
    assert mock_st.error.call_count == 1
    error_msg = mock_st.error.call_args[0][0]
    assert 'proj.dset.tbl' in error_msg

@patch('bq_utils.pandas_gbq.read_gbq')
@patch('bq_utils.st')
def test_load_table_from_bigquery_empty_table(mock_st, mock_read_gbq):
    """
    Test that load_table_from_bigquery handles empty tables correctly.
    """
    empty_df = pd.DataFrame()
    mock_read_gbq.return_value = empty_df
    
    df = load_table_from_bigquery('proj', 'dset', 'tbl')
    
    assert df.empty
    # Should still show success message (query succeeded, table is just empty)
    assert mock_st.success.call_count == 1

# --- Tests for read_from_bigquery ---
@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_success(mock_read_gbq):
    """
    Test that read_from_bigquery successfully retrieves specific records
    by FHRSID from BigQuery.
    """
    expected_df = pd.DataFrame({'fhrsid': ['123'], 'BusinessName': ['Test Restaurant']})
    mock_read_gbq.return_value = expected_df
    
    df = read_from_bigquery(['123'], 'proj', 'dset', 'tbl')
    
    # Verify correct data is returned
    pd.testing.assert_frame_equal(df, expected_df)
    assert 'fhrsid' in df.columns
    assert df['fhrsid'].iloc[0] == '123'

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_multiple_fhrsids(mock_read_gbq):
    """
    Test that read_from_bigquery can handle multiple FHRSIDs in a single query.
    """
    expected_df = pd.DataFrame({'fhrsid': ['123', '456', '789']})
    mock_read_gbq.return_value = expected_df
    
    df = read_from_bigquery(['123', '456', '789'], 'proj', 'dset', 'tbl')
    
    assert len(df) == 3
    assert list(df['fhrsid']) == ['123', '456', '789']

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_not_found(mock_read_gbq):
    """
    Test that read_from_bigquery returns empty DataFrame when FHRSIDs don't exist.
    """
    mock_read_gbq.return_value = pd.DataFrame()
    
    df = read_from_bigquery(['999'], 'proj', 'dset', 'tbl')
    
    assert df.empty

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_error_handling(mock_read_gbq):
    """
    Test that read_from_bigquery raises appropriate error when BigQuery fails.
    """
    mock_read_gbq.side_effect = Exception("Connection failed")
    
    with pytest.raises(BigQueryExecutionError) as exc_info:
        read_from_bigquery(['123'], 'proj', 'dset', 'tbl')
    
    assert "Connection failed" in str(exc_info.value)

# --- Tests for update_manual_review ---
@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_success(mock_client_constructor, mock_st):
    """
    Test that update_manual_review successfully updates multiple records
    and provides appropriate feedback.
    """
    mock_client = mock_client_constructor.return_value
    mock_job = mock_client.query.return_value
    fhrsid_list = ["101", "102", "103"]
    manual_review_value = "BatchApproved"
    
    result = update_manual_review(fhrsid_list, manual_review_value, "proj", "dset", "tbl")

    # Verify success behavior
    assert result is True
    
    # Verify BigQuery operations were executed
    assert mock_client.query.call_count == 1
    mock_job.result.assert_called_once()
    
    # Verify user feedback
    assert mock_st.success.call_count == 1
    success_msg = mock_st.success.call_args[0][0]
    assert "101, 102, 103" in success_msg
    assert "BatchApproved" in success_msg

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_single_record(mock_client_constructor, mock_st):
    """
    Test that update_manual_review works correctly with a single FHRSID.
    """
    mock_client = mock_client_constructor.return_value
    mock_job = mock_client.query.return_value
    
    result = update_manual_review(["999"], "Approved", "proj", "dset", "tbl")
    
    assert result is True
    assert mock_st.success.call_count == 1

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_bq_error(mock_client_constructor, mock_st):
    """
    Test that update_manual_review returns False and displays an error message
    when BigQuery operations fail.
    """
    mock_client = mock_client_constructor.return_value
    mock_client.query.side_effect = exceptions.GoogleCloudError("Test BQ Error")
    fhrsid_list = ["201", "202"]
    
    result = update_manual_review(fhrsid_list, "BatchRejected", "proj", "dset", "tbl")

    # Verify function returns False on error (behavior, not implementation)
    assert result is False
    
    # Verify error message contains expected information (flexible assertion)
    assert mock_st.error.call_count == 1
    error_call_args = mock_st.error.call_args[0][0]
    assert "201, 202" in error_call_args
    assert "Error updating manual_review" in error_call_args

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_empty_list(mock_client_constructor, mock_st):
    """
    Test that update_manual_review handles empty FHRSID list gracefully
    without attempting BigQuery operations.
    """
    result = update_manual_review([], "Approved", "proj", "dset", "tbl")
    
    # Verify no update attempted
    assert result is False
    mock_client_constructor.return_value.query.assert_not_called()
    
    # Verify user is warned
    assert mock_st.warning.call_count == 1
    warning_msg = mock_st.warning.call_args[0][0]
    assert "No FHRSIDs" in warning_msg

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