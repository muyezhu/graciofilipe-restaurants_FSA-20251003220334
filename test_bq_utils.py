import pytest
import pandas as pd
from unittest.mock import patch, MagicMock
from pandas_gbq.gbq import GenericGBQException
from bq_utils import read_from_bigquery, update_manual_review # Ensure this import matches your file structure
from google.cloud import bigquery, exceptions # Import exceptions for error testing


@patch('bq_utils.read_gbq')
def test_read_from_bigquery_uses_pandas_gbq(mock_read_gbq):
    mock_df = pd.DataFrame({'some_column': [1, 2]})
    mock_read_gbq.return_value = mock_df

    project_id = "test-project"
    dataset_id = "test-dataset"
    table_id = "test-table"
    fhrsid_list = ["12345", "67890"]

    result_df = read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    assert result_df.equals(mock_df)
    mock_read_gbq.assert_called_once()
    args, kwargs = mock_read_gbq.call_args
    assert "WHERE fhrsid IN UNNEST(@fhrsid_list)" in args[0]
    assert kwargs["project_id"] == project_id

    configuration = kwargs["configuration"]
    parameter = configuration["query"]["queryParameters"][0]
    array_values = parameter["parameterValue"]["arrayValues"]
    assert [item["value"] for item in array_values] == fhrsid_list


@patch('bq_utils.read_gbq', side_effect=GenericGBQException('boom'))
def test_read_from_bigquery_raises_custom_error(mock_read_gbq):
    with pytest.raises(Exception) as exc_info:
        read_from_bigquery(["12345"], "proj", "dset", "tbl")

    assert "pandas_gbq" in str(exc_info.value)

# --- Tests for update_manual_review ---

@patch('bq_utils.st') # Mock Streamlit
@patch('bq_utils.bigquery.Client') # Mock BigQuery Client
def test_update_manual_review_success(mock_bq_client_constructor, mock_st):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_query_job = MagicMock()
    mock_bq_client_instance.query.return_value = mock_query_job
    mock_query_job.result.return_value = None # Simulate successful job completion

    fhrsid = "123"
    manual_review_value = "Approved"
    project_id = "test-proj"
    dataset_id = "test-dset"
    table_id = "test-tbl"

    result = update_manual_review([fhrsid], manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.assert_called_once_with(project=project_id)

    expected_query = f"""
        UPDATE `{project_id}.{dataset_id}.{table_id}`
        SET manual_review = @manual_review_value
        WHERE fhrsid IN UNNEST(@fhrsid_list)
    """

    # Check job_config and query parameters
    # We need to inspect the call_args for client.query
    args, kwargs = mock_bq_client_instance.query.call_args
    actual_query = args[0]
    job_config = kwargs.get('job_config')

    # Normalize whitespace for query comparison (optional, but good for robustness)
    assert "".join(actual_query.split()) == "".join(expected_query.split())

    assert job_config is not None
    scalar_param_actual = next(p for p in job_config.query_parameters if p.name == "manual_review_value")
    assert isinstance(scalar_param_actual, bigquery.ScalarQueryParameter)
    assert scalar_param_actual.value == manual_review_value

    array_param_actual = next(p for p in job_config.query_parameters if p.name == "fhrsid_list")
    assert isinstance(array_param_actual, bigquery.ArrayQueryParameter)
    assert array_param_actual.array_type == "STRING"
    assert array_param_actual.values == [fhrsid]

    mock_query_job.result.assert_called_once()
    mock_st.success.assert_called_once_with(
        f"Successfully updated manual_review for FHRSIDs: {fhrsid} to '{manual_review_value}'."
    )
    assert result is True

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_bq_error_on_result(mock_bq_client_constructor, mock_st):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_query_job = MagicMock()
    mock_bq_client_instance.query.return_value = mock_query_job
    mock_query_job.result.side_effect = exceptions.GoogleCloudError("Test BQ API Error on result")

    fhrsid = "456"
    manual_review_value = "Rejected"
    project_id = "test-proj"
    dataset_id = "test-dset"
    table_id = "test-tbl"

    result = update_manual_review([fhrsid], manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.assert_called_once_with(project=project_id)
    mock_bq_client_instance.query.assert_called_once() # Query was called
    mock_query_job.result.assert_called_once() # result() was called
    mock_st.error.assert_called_once()
    error_message = mock_st.error.call_args[0][0]
    assert f"Error updating manual_review for FHRSIDs: {fhrsid}:" in error_message
    assert "Test BQ API Error on result" in error_message
    assert result is False

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_bq_error_on_query(mock_bq_client_constructor, mock_st):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_bq_client_instance.query.side_effect = exceptions.GoogleCloudError("Test BQ API Error on query")

    fhrsid = "789"
    manual_review_value = "Pending"
    project_id = "test-proj"
    dataset_id = "test-dset"
    table_id = "test-tbl"

    result = update_manual_review([fhrsid], manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.assert_called_once_with(project=project_id)
    mock_bq_client_instance.query.assert_called_once() # Query was called
    mock_st.error.assert_called_once()
    error_message = mock_st.error.call_args[0][0]
    assert f"Error updating manual_review for FHRSIDs: {fhrsid}:" in error_message
    assert "Test BQ API Error on query" in error_message
    assert result is False

# To run these tests, use pytest from your terminal in the project directory
# Ensure google-cloud-bigquery and streamlit are installed or properly mocked if not in test environment
# Example: pip install pytest google-cloud-bigquery streamlit
# Then run: pytest
# (Note: Streamlit is only used for st.success/st.error, which are mocked here)

# If you had a class structure:
# import unittest
# class TestUpdateManualReview(unittest.TestCase):
#     @patch('bq_utils.st')
#     @patch('bq_utils.bigquery.Client')
#     def test_update_manual_review_success(self, mock_bq_client_constructor, mock_st):
#         # ... same logic ...
#         pass # etc.
# if __name__ == '__main__':
#    unittest.main()
# But pytest style is fine as shown above.


# --- Tests for update_manual_review (Batch Operations) ---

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

    scalar_param_actual = next(p for p in job_config.query_parameters if p.name == "manual_review_value")
    assert isinstance(scalar_param_actual, bigquery.ScalarQueryParameter)
    assert scalar_param_actual.value == manual_review_value

    array_param_actual = next(p for p in job_config.query_parameters if p.name == "fhrsid_list")
    assert isinstance(array_param_actual, bigquery.ArrayQueryParameter)
    assert array_param_actual.array_type == "STRING"
    assert array_param_actual.values == fhrsid_list

    mock_query_job.result.assert_called_once()
    mock_st.success.assert_called_once_with(f"Successfully updated manual_review for FHRSIDs: {', '.join(fhrsid_list)} to '{manual_review_value}'.")
    assert result is True

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_bq_error(mock_bq_client_constructor, mock_st):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_query_job = MagicMock()
    mock_bq_client_instance.query.return_value = mock_query_job
    mock_query_job.result.side_effect = exceptions.GoogleCloudError("Test BQ API Error on batch update")

    fhrsid_list = ["201", "202"]
    manual_review_value = "BatchRejected"
    project_id = "batch-proj"
    dataset_id = "batch-dset"
    table_id = "batch-tbl"

    result = update_manual_review(fhrsid_list, manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.assert_called_once_with(project=project_id)
    mock_bq_client_instance.query.assert_called_once()
    mock_query_job.result.assert_called_once()
    # Check that the print statement for backend logging was also called
    mock_st.error.assert_called_once()
    batch_error_message = mock_st.error.call_args[0][0]
    assert f"Error updating manual_review for FHRSIDs: {', '.join(fhrsid_list)}:" in batch_error_message
    assert "Test BQ API Error on batch update" in batch_error_message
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

