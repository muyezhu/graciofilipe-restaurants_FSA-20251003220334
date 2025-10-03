import pytest
import pandas as pd
from unittest.mock import patch, MagicMock, call
from bq_utils import read_from_bigquery, update_manual_review, BigQueryExecutionError
from google.cloud import bigquery, exceptions

# --- Tests for read_from_bigquery with pandas-gbq ---

@patch('bq_utils.print')
@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_success(mock_read_gbq, mock_print):
    """
    Tests successful data retrieval using pandas_gbq.read_gbq.
    """
    expected_df = pd.DataFrame({'fhrsid': ['123', '456']})
    mock_read_gbq.return_value = expected_df

    fhrsid_list = ["123", "456"]
    project_id = "test-proj"
    dataset_id = "test-dset"
    table_id = "test-tbl"

    df = read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    pd.testing.assert_frame_equal(df, expected_df)
    
    expected_query = f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}` WHERE fhrsid IN UNNEST(@fhrsid_list)"
    
    # Check that read_gbq was called
    mock_read_gbq.assert_called_once()
    args, kwargs = mock_read_gbq.call_args
    
    assert args[0] == expected_query
    assert kwargs['project_id'] == project_id
    
    # Check query configuration
    config = kwargs['configuration']
    assert config['query']['parameterMode'] == 'NAMED'
    params = config['query']['queryParameters']
    assert len(params) == 1
    assert params[0]['name'] == 'fhrsid_list'
    param_values = [item['value'] for item in params[0]['parameterValue']['arrayValues']]
    assert param_values == fhrsid_list

@patch('bq_utils.print')
@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_empty_result(mock_read_gbq, mock_print):
    """
    Tests the case where the query executes but returns an empty DataFrame.
    """
    mock_read_gbq.return_value = pd.DataFrame()

    fhrsid_list = ["nonexistent"]
    project_id = "test-proj"
    dataset_id = "test-dset"
    table_id = "test-tbl"

    df = read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    assert df is None
    mock_read_gbq.assert_called_once()

@patch('bq_utils.print')
@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_raises_exception(mock_read_gbq, mock_print):
    """
    Tests that a pandas_gbq exception is caught and re-raised as BigQueryExecutionError.
    """
    error_message = "Pandas GBQ Error"
    mock_read_gbq.side_effect = Exception(error_message)

    fhrsid_list = ["123"]
    project_id = "test-proj"
    dataset_id = "test-dset"
    table_id = "test-tbl"

    with pytest.raises(BigQueryExecutionError) as excinfo:
        read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)
    
    assert error_message in str(excinfo.value)

# --- Tests for update_manual_review ---

@patch('bq_utils.st') # Mock Streamlit
@patch('bq_utils.bigquery.Client') # Mock BigQuery Client
def test_update_manual_review_batch_success(mock_bq_client_constructor, mock_st):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_query_job = MagicMock()
    mock_bq_client_instance.query.return_value = mock_query_job
    mock_query_job.result.return_value = None # Simulate successful job completion

    fhrsid_list = ["101", "102", "103"]
    manual_review_value = "BatchApproved"
    project_id = "batch-proj"
    dataset_id = "batch-dset"
    table_id = "batch-tbl"

    result = update_manual_review(fhrsid_list, manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.assert_called_once_with(project=project_id)

    expected_query = f"""
        UPDATE `{project_id}.{dataset_id}.{table_id}`
        SET manual_review = @manual_review_value
        WHERE fhrsid IN UNNEST(@fhrsid_list)
    """
    args, kwargs = mock_bq_client_instance.query.call_args
    actual_query = args[0]
    job_config = kwargs.get('job_config')

    assert "".join(actual_query.split()) == "".join(expected_query.split())
    assert job_config is not None

    # Reconstruct what the expected parameters *would* be and check against them.
    # This is more robust than deep-diving into the mock object's structure.
    sent_params = {p.name: p for p in job_config.query_parameters}
    assert "manual_review_value" in sent_params
    assert sent_params["manual_review_value"].value == manual_review_value
    assert sent_params["manual_review_value"].type_ == "STRING"
    
    assert "fhrsid_list" in sent_params
    assert sent_params["fhrsid_list"].values == fhrsid_list
    assert sent_params["fhrsid_list"].array_type == "STRING"

    mock_query_job.result.assert_called_once()
    mock_st.success.assert_called_once_with(f"Successfully updated manual_review for FHRSIDs: {', '.join(fhrsid_list)} to '{manual_review_value}'.")
    assert result is True

@patch('bq_utils.print')
@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_bq_error(mock_bq_client_constructor, mock_st, mock_print):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_query_job = MagicMock()
    mock_bq_client_instance.query.return_value = mock_query_job
    error_message = "Test BQ API Error on batch update"
    gcp_error = exceptions.GoogleCloudError(error_message)
    mock_query_job.result.side_effect = gcp_error

    fhrsid_list = ["201", "202"]
    manual_review_value = "BatchRejected"
    project_id = "batch-proj"
    dataset_id = "batch-dset"
    table_id = "batch-tbl"

    result = update_manual_review(fhrsid_list, manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.assert_called_once_with(project=project_id)
    mock_bq_client_instance.query.assert_called_once()
    mock_query_job.result.assert_called_once()
    
    # The actual error message includes the exception object's string representation
    expected_error_str = f"Error updating manual_review for FHRSIDs: {', '.join(fhrsid_list)}: {gcp_error}"
    mock_st.error.assert_called_once_with(expected_error_str)
    mock_print.assert_called_once_with(expected_error_str)
    assert result is False

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_empty_list(mock_bq_client_constructor, mock_st):
    fhrsid_list = []
    manual_review_value = "BatchEmpty"
    project_id = "batch-proj"
    dataset_id = "batch-dset"
    table_id = "batch-tbl"

    result = update_manual_review(fhrsid_list, manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.return_value.query.assert_not_called() # Ensure query is not made
    mock_st.warning.assert_called_once_with("No FHRSIDs provided for update.")
    assert result is False