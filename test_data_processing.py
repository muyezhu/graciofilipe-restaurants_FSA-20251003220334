import pytest
import pandas as pd
from unittest.mock import patch
from data_processing import load_master_data_from_bq, process_and_update_master_data

# Test cases for load_master_data_from_bq
@patch('data_processing.load_table_from_bigquery')
def test_load_master_data_from_bq_initializes_manual_review(mock_load_table_from_bq):
    """
    Tests that load_master_data_from_bq initializes 'manual_review' to 'not reviewed'
    if it's missing from a record and handles NaN values correctly.
    """
    input_data = pd.DataFrame([
        {"FHRSID": "1", "BusinessName": "Restaurant A", "manual_review": None},
        {"FHRSID": "2", "BusinessName": "Restaurant B", "manual_review": "reviewed"},
        {"FHRSID": "3", "BusinessName": "Restaurant C", "gemini_insights": "has_insight"}, # manual_review is NaN here
    ])
    mock_load_table_from_bq.return_value = input_data

    result = load_master_data_from_bq("proj", "data", "table")

    expected_data = [
        {"FHRSID": "1", "BusinessName": "Restaurant A", "manual_review": "not reviewed", "gemini_insights": None},
        {"FHRSID": "2", "BusinessName": "Restaurant B", "manual_review": "reviewed", "gemini_insights": None},
        {"FHRSID": "3", "BusinessName": "Restaurant C", "gemini_insights": "has_insight", "manual_review": "not reviewed"},
    ]
    
    result_sorted = sorted(result, key=lambda x: x['FHRSID'])
    expected_sorted = sorted(expected_data, key=lambda x: x['FHRSID'])
    
    assert result_sorted == expected_sorted, "Data did not match expected output"

@patch('data_processing.load_table_from_bigquery')
def test_load_master_data_from_bq_empty_input(mock_load_table_from_bq):
    """
    Tests that load_master_data_from_bq returns an empty list when the BigQuery table is empty.
    """
    mock_load_table_from_bq.return_value = pd.DataFrame()
    result = load_master_data_from_bq("proj", "data", "table")
    assert result == []

# Test cases for process_and_update_master_data
def test_process_and_update_master_data_initializes_fields_for_new_records():
    master_data = [{"FHRSID": "1", "BusinessName": "Existing Restaurant", "manual_review": "reviewed"}]
    api_data = {
        "FHRSEstablishment": {
            "EstablishmentCollection": {
                "EstablishmentDetail": [
                    {"FHRSID": "2", "BusinessName": "New Restaurant 1"},
                    {"FHRSID": "1", "BusinessName": "Existing Restaurant Updated Info"}
                ]
            }
        }
    }

    with patch('data_processing.datetime') as mock_datetime:
        mock_datetime.now.return_value.strftime.return_value = "2024-01-01"
        updated_master_data, new_restaurants_count = process_and_update_master_data(master_data, api_data)

        assert new_restaurants_count == 1
        assert len(updated_master_data) == 2
        new_restaurant = next(r for r in updated_master_data if r["FHRSID"] == "2")
        assert new_restaurant["manual_review"] == "not reviewed"
        assert new_restaurant["first_seen"] == "2024-01-01"

def test_process_and_update_master_data_fhrsid_type_consistency():
    master_data = [{"FHRSID": 123, "BusinessName": "Integer ID Restaurant"}]
    api_data = {
        "FHRSEstablishment": {
            "EstablishmentCollection": {
                "EstablishmentDetail": [{"FHRSID": "123", "BusinessName": "String ID Restaurant"}]
            }
        }
    }
    _, new_count = process_and_update_master_data(list(master_data), api_data)
    assert new_count == 0, "Should not add a new record if FHRSID matches as string"

def test_process_and_update_master_data_no_new_records():
    master_data = [{"FHRSID": "1", "BusinessName": "Restaurant A", "manual_review": "reviewed"}]
    api_data = {
        "FHRSEstablishment": {
            "EstablishmentCollection": {
                "EstablishmentDetail": [{"FHRSID": "1", "BusinessName": "Restaurant A Updated"}]
            }
        }
    }
    updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
    assert new_count == 0
    assert len(updated_data) == 1

def test_process_and_update_master_data_empty_api_details():
    master_data = [{"FHRSID": "1", "BusinessName": "Restaurant A"}]
    api_data = {"FHRSEstablishment": {"EstablishmentCollection": {"EstablishmentDetail": []}}}
    updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
    assert new_count == 0
    assert len(updated_data) == 1

def test_process_and_update_master_data_malformed_api_data():
    master_data = [{"FHRSID": "1", "BusinessName": "Restaurant A"}]
    malformed_inputs = [
        {"FHRSEstablishment": {"EstablishmentCollection": {}}},
        {"FHRSEstablishment": {}},
        {}
    ]
    for api_data in malformed_inputs:
        updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
        assert new_count == 0
        assert len(updated_data) == 1