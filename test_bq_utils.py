import pytest
import pandas as pd
import numpy as np
from unittest.mock import patch, MagicMock, call, ANY # Added ANY
from bq_utils import (
    read_from_bigquery, update_manual_review, BigQueryExecutionError,
    write_to_bigquery, sanitize_column_name, load_all_data_from_bq,
    append_to_bigquery, ORIGINAL_COLUMNS_TO_KEEP, get_existing_fhrsids
)
from google.cloud import bigquery, exceptions
from google.auth.exceptions import DefaultCredentialsError # Added import

# Attempt to import GenericGBQException for more specific error testing if available
try:
    from pandas_gbq.gbq import GenericGBQException
except ImportError:
    GenericGBQException = None # Fallback if pandas_gbq is not installed or structure differs

# --- Tests for load_all_data_from_bq ---

@patch('bq_utils.pandas_gbq.read_gbq')
def test_load_all_data_from_bq_success(mock_read_gbq):
    """Test successful data loading and conversion to list of dicts."""
    sample_data = {'col1': [1, 2], 'col2': ['a', 'b']}
    mock_df = pd.DataFrame(sample_data)
    mock_read_gbq.return_value = mock_df

    project_id = 'test-proj'
    dataset_id = 'test-dset'
    table_id = 'test-tbl'

    result = load_all_data_from_bq(project_id, dataset_id, table_id)
    expected_result = [{'col1': 1, 'col2': 'a'}, {'col1': 2, 'col2': 'b'}]

    assert result == expected_result
    mock_read_gbq.assert_called_once_with(f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}`", project_id=project_id)

@patch('bq_utils.pandas_gbq.read_gbq')
def test_load_all_data_from_bq_empty_table(mock_read_gbq):
    """Test loading from an empty table returns an empty list."""
    mock_df = pd.DataFrame()
    mock_read_gbq.return_value = mock_df

    project_id = 'test-proj'
    dataset_id = 'test-dset'
    table_id = 'empty-tbl'

    result = load_all_data_from_bq(project_id, dataset_id, table_id)

    assert result == []
    mock_read_gbq.assert_called_once_with(f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}`", project_id=project_id)

@patch('bq_utils.pandas_gbq.read_gbq')
@patch('builtins.print') # Mock print to check error logging
def test_load_all_data_from_bq_pandas_gbq_exception(mock_print, mock_read_gbq):
    """Test that GenericGBQException is caught and returns an empty list."""
    project_id = 'test-proj'
    dataset_id = 'test-dset'
    table_id = 'gbq-exception-tbl'
    error_message = "Simulated pandas_gbq.gbq.GenericGBQException"
    if GenericGBQException:
        mock_read_gbq.side_effect = GenericGBQException(error_message)
    else: # Fallback if GenericGBQException is not available
        mock_read_gbq.side_effect = Exception(error_message)


    result = load_all_data_from_bq(project_id, dataset_id, table_id)

    assert result == []
    mock_read_gbq.assert_called_once_with(f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}`", project_id=project_id)
    # Check if error was printed (optional, but good for verifying logging)
    mock_print.assert_any_call(f"Error loading data from BigQuery table {project_id}.{dataset_id}.{table_id}: {error_message}")

@patch('bq_utils.pandas_gbq.read_gbq')
@patch('builtins.print')
def test_load_all_data_from_bq_google_auth_exception(mock_print, mock_read_gbq):
    """Test that DefaultCredentialsError is caught and returns an empty list."""
    project_id = 'test-proj'
    dataset_id = 'test-dset'
    table_id = 'auth-exception-tbl'
    error_message = "Simulated DefaultCredentialsError"
    mock_read_gbq.side_effect = DefaultCredentialsError(error_message)

    result = load_all_data_from_bq(project_id, dataset_id, table_id)

    assert result == []
    mock_read_gbq.assert_called_once_with(f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}`", project_id=project_id)
    mock_print.assert_any_call(f"Error loading data from BigQuery table {project_id}.{dataset_id}.{table_id}: {error_message}")

@patch('bq_utils.pandas_gbq.read_gbq')
@patch('builtins.print')
def test_load_all_data_from_bq_generic_exception(mock_print, mock_read_gbq):
    """Test that a generic Exception is caught and returns an empty list."""
    project_id = 'test-proj'
    dataset_id = 'test-dset'
    table_id = 'generic-exception-tbl'
    error_message = "Simulated generic Exception"
    mock_read_gbq.side_effect = Exception(error_message)

    result = load_all_data_from_bq(project_id, dataset_id, table_id)

    assert result == []
    mock_read_gbq.assert_called_once_with(f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}`", project_id=project_id)
    mock_print.assert_any_call(f"An unexpected error occurred while loading data from BigQuery table {project_id}.{dataset_id}.{table_id}: {error_message}")

# --- Tests for read_from_bigquery (New implementation with pandas-gbq) ---

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_success(mock_read_gbq):
    """Test successful data retrieval with pandas_gbq.read_gbq."""
    expected_df = pd.DataFrame({'fhrsid': ["123"], 'data': ['test data']}) # FHRSID is string
    mock_read_gbq.return_value = expected_df

    fhrsid_list = ["123", "456"] # List of strings
    project_id = "test-project"
    dataset_id = "test-dataset"
    table_id = "test-table"

    expected_query = f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}` WHERE fhrsid IN UNNEST(@fhrsid_list)"
    expected_configuration = {
        'query': {
            'queryParameters': [
                {
                    'name': 'fhrsid_list',
                    'parameterType': {'type': 'ARRAY', 'arrayType': {'type': 'STRING'}}, # Changed to STRING
                    'parameterValue': {'arrayValues': [{'value': "123"}, {'value': "456"}]} # List of strings
                }
            ]
        }
    }

    df_result = read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    mock_read_gbq.assert_called_once_with(
        expected_query,
        project_id=project_id,
        configuration=expected_configuration
    )
    pd.testing.assert_frame_equal(df_result, expected_df)

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_empty_result(mock_read_gbq):
    """Test retrieval of an empty DataFrame when no data is found for non-empty input list."""
    mock_read_gbq.return_value = pd.DataFrame()

    fhrsid_list = ["789"] # List of strings
    project_id = "test-project"
    dataset_id = "test-dataset"
    table_id = "test-table"

    expected_query = f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}` WHERE fhrsid IN UNNEST(@fhrsid_list)"
    expected_configuration = {
        'query': {
            'queryParameters': [
                {
                    'name': 'fhrsid_list',
                    'parameterType': {'type': 'ARRAY', 'arrayType': {'type': 'STRING'}}, # Changed to STRING
                    'parameterValue': {'arrayValues': [{'value': "789"}]} # List of strings
                }
            ]
        }
    }

    df_result = read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    mock_read_gbq.assert_called_once_with(
        expected_query,
        project_id=project_id,
        configuration=expected_configuration
    )
    assert df_result.empty

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_empty_input_list(mock_read_gbq):
    """Test behavior when the input fhrsid_list is empty."""
    mock_read_gbq.return_value = pd.DataFrame()

    fhrsid_list = []
    project_id = "test-project"
    dataset_id = "test-dataset"
    table_id = "test-table"

    expected_query = f"SELECT * FROM `{project_id}.{dataset_id}.{table_id}` WHERE fhrsid IN UNNEST(@fhrsid_list)"
    expected_configuration = {
        'query': {
            'queryParameters': [
                {
                    'name': 'fhrsid_list',
                    'parameterType': {'type': 'ARRAY', 'arrayType': {'type': 'STRING'}}, # Changed to STRING
                    'parameterValue': {'arrayValues': []} # Remains empty, type change is key
                }
            ]
        }
    }

    df_result = read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    mock_read_gbq.assert_called_once_with(
        expected_query,
        project_id=project_id,
        configuration=expected_configuration
    )
    assert df_result.empty

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_raises_bigqueryexecutionerror_on_generic_exception(mock_read_gbq):
    """Test that BigQueryExecutionError is raised for generic exceptions from read_gbq."""
    mock_read_gbq.side_effect = Exception("Simulated generic error from read_gbq")

    fhrsid_list = ["101"] # List of strings
    project_id = "test-project"
    dataset_id = "test-dataset"
    table_id = "test-table"

    with pytest.raises(BigQueryExecutionError) as excinfo:
        read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    assert "Simulated generic error from read_gbq" in str(excinfo.value)

if GenericGBQException:
    @patch('bq_utils.pandas_gbq.read_gbq')
    def test_read_from_bigquery_raises_bigqueryexecutionerror_on_genericgbqexception(mock_read_gbq):
        """Test that BigQueryExecutionError is raised for pandas_gbq.gbq.GenericGBQException."""
        mock_read_gbq.side_effect = GenericGBQException("Simulated GenericGBQException")

        fhrsid_list = ["102"] # List of strings
        project_id = "test-project"
        dataset_id = "test-dataset"
        table_id = "test-table"

        with pytest.raises(BigQueryExecutionError) as excinfo:
            read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

        assert "Simulated GenericGBQException" in str(excinfo.value)

@patch('bq_utils.pandas_gbq.read_gbq')
def test_read_from_bigquery_raises_bigqueryexecutionerror_on_googleclouderror(mock_read_gbq):
    """Test that BigQueryExecutionError is raised for google.cloud.exceptions.GoogleCloudError."""
    mock_read_gbq.side_effect = exceptions.GoogleCloudError("Simulated GoogleCloudError")

    fhrsid_list = ["103"] # List of strings
    project_id = "test-project"
    dataset_id = "test-dataset"
    table_id = "test-table"

    with pytest.raises(BigQueryExecutionError) as excinfo:
        read_from_bigquery(fhrsid_list, project_id, dataset_id, table_id)

    assert "Simulated GoogleCloudError" in str(excinfo.value)


# --- Tests for update_manual_review (Batch Operations) ---

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_success(mock_bq_client_constructor, mock_st):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_query_job = MagicMock()
    mock_bq_client_instance.query.return_value = mock_query_job
    mock_query_job.result.return_value = None

    fhrsid_list = ["101", "102", "103"] # List of strings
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

    expected_params = [
        bigquery.ScalarQueryParameter("manual_review_value", "STRING", manual_review_value),
        bigquery.ArrayQueryParameter("fhrsid_list", "STRING", fhrsid_list), # Changed to STRING
    ]

    # Ensure job_config.query_parameters is not None before checking its length
    assert job_config.query_parameters is not None, "job_config.query_parameters should not be None"
    assert len(job_config.query_parameters) == len(expected_params)

    scalar_param_actual = next(p for p in job_config.query_parameters if p.name == "manual_review_value")
    scalar_param_expected = next(p for p in expected_params if p.name == "manual_review_value")
    assert scalar_param_actual.name == scalar_param_expected.name
    assert scalar_param_actual.type_ == scalar_param_expected.type_ # Fixed: Access .type_ directly
    assert scalar_param_actual.value == scalar_param_expected.value # Fixed: Access .value directly

    array_param_actual = next(p for p in job_config.query_parameters if p.name == "fhrsid_list")
    array_param_expected = next(p for p in expected_params if p.name == "fhrsid_list")
    assert array_param_actual.name == array_param_expected.name
    assert array_param_actual.array_type == array_param_expected.array_type # Fixed: array_type is the string itself

    # Compare array values carefully
    # Fixed: Access .values directly on ArrayQueryParameter, and then .value for each item if they are Structs/Scalars
    # For simple array of strings, it's just array_param_actual.values
    actual_array_values = array_param_actual.values
    expected_array_values = array_param_expected.values
    assert actual_array_values == expected_array_values


    mock_query_job.result.assert_called_once()
    fhrsid_list_str = [str(f_id) for f_id in fhrsid_list] # Convert to strings for join
    mock_st.success.assert_called_once_with(f"Successfully updated manual_review for FHRSIDs: {', '.join(fhrsid_list_str)} to '{manual_review_value}'.")
    assert result is True

@patch('bq_utils.st')
@patch('bq_utils.bigquery.Client')
def test_update_manual_review_batch_bq_error(mock_bq_client_constructor, mock_st):
    mock_bq_client_instance = mock_bq_client_constructor.return_value
    mock_query_job = MagicMock()
    mock_bq_client_instance.query.return_value = mock_query_job
    mock_query_job.result.side_effect = exceptions.GoogleCloudError("Test BQ API Error on batch update")

    fhrsid_list = ["201", "202"] # List of strings
    manual_review_value = "BatchRejected"
    project_id = "batch-proj"
    dataset_id = "batch-dset"
    table_id = "batch-tbl"

    result = update_manual_review(fhrsid_list, manual_review_value, project_id, dataset_id, table_id)

    mock_bq_client_constructor.assert_called_once_with(project=project_id)
    mock_bq_client_instance.query.assert_called_once()
    mock_query_job.result.assert_called_once()

    # Using ANY for the exception part of the message for robustness
    mock_st.error.assert_called_once_with(ANY)
    actual_error_call_args = mock_st.error.call_args[0][0]
    # Check that the core parts of the message are present
    # Convert integer list to string list for join in assertion
    fhrsid_list_str = [str(f_id) for f_id in fhrsid_list]
    assert f"Error updating manual_review for FHRSIDs: {', '.join(fhrsid_list_str)}:" in actual_error_call_args
    assert "Test BQ API Error on batch update" in actual_error_call_args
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

    mock_bq_client_constructor.return_value.query.assert_not_called()
    mock_st.warning.assert_called_once_with("No FHRSIDs provided for update.")
    assert result is False


# --- Tests for get_existing_fhrsids ---

@patch('bq_utils.pandas_gbq.read_gbq')
def test_get_existing_fhrsids_found(mock_read_gbq):
    """Test that get_existing_fhrsids returns a set of FHRSIDs that are found."""
    # Mock DataFrame returned by BigQuery
    mock_df = pd.DataFrame({'fhrsid': ["101", "103"]})
    mock_read_gbq.return_value = mock_df

    fhrsid_list = ["101", "102", "103", "104"]
    project_id = "test-proj"
    dataset_id = "test-dset"
    table_id = "test-tbl"

    result_set = get_existing_fhrsids(fhrsid_list, project_id, dataset_id, table_id)

    # Assert the returned set is correct
    assert result_set == {"101", "103"}

    # Assert that read_gbq was called correctly
    expected_query = f"SELECT DISTINCT fhrsid FROM `{project_id}.{dataset_id}.{table_id}` WHERE fhrsid IN UNNEST(@fhrsid_list)"
    mock_read_gbq.assert_called_once()
    called_args, called_kwargs = mock_read_gbq.call_args
    assert called_args[0] == expected_query
    assert called_kwargs['project_id'] == project_id
    # Check the query parameters
    config = called_kwargs['configuration']
    params = config['query']['queryParameters']
    assert params[0]['name'] == 'fhrsid_list'
    param_values = {v['value'] for v in params[0]['parameterValue']['arrayValues']}
    assert param_values == set(fhrsid_list)


@patch('bq_utils.pandas_gbq.read_gbq')
def test_get_existing_fhrsids_none_found(mock_read_gbq):
    """Test that get_existing_fhrsids returns an empty set when no FHRSIDs are found."""
    # Mock an empty DataFrame response
    mock_read_gbq.return_value = pd.DataFrame(columns=['fhrsid'])

    fhrsid_list = ["201", "202"]
    result_set = get_existing_fhrsids(fhrsid_list, "p", "d", "t")

    assert result_set == set()


def test_get_existing_fhrsids_empty_input_list():
    """Test that get_existing_fhrsids returns an empty set for an empty input list without calling BQ."""
    with patch('bq_utils.pandas_gbq.read_gbq') as mock_read_gbq:
        result_set = get_existing_fhrsids([], "p", "d", "t")
        assert result_set == set()
        mock_read_gbq.assert_not_called()


@patch('bq_utils.pandas_gbq.read_gbq')
@patch('bq_utils.st.error')
def test_get_existing_fhrsids_handles_exception(mock_st_error, mock_read_gbq):
    """Test that get_existing_fhrsids returns an empty set and logs an error when an exception occurs."""
    mock_read_gbq.side_effect = Exception("BigQuery connection failed")

    fhrsid_list = ["301", "302"]
    result_set = get_existing_fhrsids(fhrsid_list, "p", "d", "t")

    assert result_set == set()
    mock_st_error.assert_called_once_with("Could not query BigQuery to check for existing FHRSIDs: BigQuery connection failed")
