import pytest
import pandas as pd
from unittest.mock import patch
from data_processing import load_master_data_from_bq, process_and_update_master_data

# Test cases for load_master_data_from_bq
@patch('data_processing.load_table_from_bigquery')
def test_load_master_data_from_bq_initializes_manual_review(mock_load_table_from_bq):
    """
    Test that load_master_data_from_bq properly initializes missing 'manual_review'
    fields to 'not reviewed' and handles NaN values gracefully.
    
    Behavior: All records without a manual_review value should get 'not reviewed'.
    """
    input_data = pd.DataFrame([
        {"FHRSID": "1", "BusinessName": "Restaurant A", "manual_review": None},
        {"FHRSID": "2", "BusinessName": "Restaurant B", "manual_review": "reviewed"},
        {"FHRSID": "3", "BusinessName": "Restaurant C", "gemini_insights": "has_insight"},
    ])
    mock_load_table_from_bq.return_value = input_data

    result = load_master_data_from_bq("proj", "data", "table")

    # Verify all records have manual_review field
    for record in result:
        assert 'manual_review' in record, "All records should have manual_review field"
        assert record['manual_review'] is not None, "manual_review should not be None"
    
    # Verify specific values
    record_1 = next(r for r in result if r['FHRSID'] == "1")
    assert record_1['manual_review'] == "not reviewed"
    
    record_2 = next(r for r in result if r['FHRSID'] == "2")
    assert record_2['manual_review'] == "reviewed"
    
    record_3 = next(r for r in result if r['FHRSID'] == "3")
    assert record_3['manual_review'] == "not reviewed"

@patch('data_processing.load_table_from_bigquery')
def test_load_master_data_from_bq_empty_input(mock_load_table_from_bq):
    """
    Test that load_master_data_from_bq handles empty BigQuery tables gracefully.
    
    Behavior: Should return empty list without errors.
    """
    mock_load_table_from_bq.return_value = pd.DataFrame()
    
    result = load_master_data_from_bq("proj", "data", "table")
    
    assert result == []
    assert isinstance(result, list)

@patch('data_processing.load_table_from_bigquery')
def test_load_master_data_from_bq_missing_credentials(mock_load_table_from_bq):
    """
    Test that load_master_data_from_bq handles incomplete BigQuery table details.
    
    Behavior: Should return empty list and provide informative message.
    """
    result = load_master_data_from_bq("", "", "")
    
    assert result == []

@patch('data_processing.load_table_from_bigquery')
def test_load_master_data_from_bq_preserves_all_fields(mock_load_table_from_bq):
    """
    Test that load_master_data_from_bq preserves all fields from BigQuery table.
    
    Behavior: All columns from the table should be present in the result.
    """
    input_data = pd.DataFrame([
        {"FHRSID": "1", "BusinessName": "Test", "RatingValue": "5", 
         "Geocode.Latitude": 51.5, "Geocode.Longitude": -0.1}
    ])
    mock_load_table_from_bq.return_value = input_data
    
    result = load_master_data_from_bq("proj", "data", "table")
    
    assert len(result) == 1
    record = result[0]
    assert "FHRSID" in record
    assert "BusinessName" in record
    assert "RatingValue" in record
    assert "Geocode.Latitude" in record
    assert "Geocode.Longitude" in record

# Test cases for process_and_update_master_data
def test_process_and_update_master_data_initializes_fields_for_new_records():
    """
    Test that process_and_update_master_data initializes required fields
    for newly discovered restaurants.
    
    Behavior: New records should get 'manual_review' = 'not reviewed' and
    'first_seen' set to current date.
    """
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

        # Verify correct count of new additions
        assert new_restaurants_count == 1
        assert len(updated_master_data) == 2
        
        # Verify new record has required fields initialized
        new_restaurant = next(r for r in updated_master_data if r["FHRSID"] == "2")
        assert new_restaurant["manual_review"] == "not reviewed"
        assert new_restaurant["first_seen"] == "2024-01-01"
        assert "BusinessName" in new_restaurant

def test_process_and_update_master_data_fhrsid_type_consistency():
    """
    Test that process_and_update_master_data handles FHRSID type mismatches.
    
    Behavior: FHRSIDs should match regardless of whether they are strings or integers.
    Integer 123 and string "123" should be treated as the same FHRSID.
    """
    master_data = [{"FHRSID": 123, "BusinessName": "Integer ID Restaurant"}]
    api_data = {
        "FHRSEstablishment": {
            "EstablishmentCollection": {
                "EstablishmentDetail": [{"FHRSID": "123", "BusinessName": "String ID Restaurant"}]
            }
        }
    }
    
    updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
    
    # Verify no duplicate is created
    assert new_count == 0, "Should not add a new record if FHRSID matches as string"
    assert len(updated_data) == 1, "Should still have exactly one record"

def test_process_and_update_master_data_no_new_records():
    """
    Test that process_and_update_master_data doesn't duplicate existing records.
    
    Behavior: When API returns only existing FHRSIDs, no new records should be added.
    """
    master_data = [{"FHRSID": "1", "BusinessName": "Restaurant A", "manual_review": "reviewed"}]
    api_data = {
        "FHRSEstablishment": {
            "EstablishmentCollection": {
                "EstablishmentDetail": [{"FHRSID": "1", "BusinessName": "Restaurant A Updated"}]
            }
        }
    }
    
    updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
    
    assert new_count == 0, "No new records should be added"
    assert len(updated_data) == 1, "Master data size should remain unchanged"

def test_process_and_update_master_data_empty_api_details():
    """
    Test that process_and_update_master_data handles empty API responses.
    
    Behavior: Empty API results should not modify master data.
    """
    master_data = [{"FHRSID": "1", "BusinessName": "Restaurant A"}]
    api_data = {"FHRSEstablishment": {"EstablishmentCollection": {"EstablishmentDetail": []}}}
    
    updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
    
    assert new_count == 0
    assert len(updated_data) == 1

def test_process_and_update_master_data_malformed_api_data():
    """
    Test that process_and_update_master_data handles malformed API responses gracefully.
    
    Behavior: Malformed responses should not crash or corrupt master data.
    """
    master_data = [{"FHRSID": "1", "BusinessName": "Restaurant A"}]
    malformed_inputs = [
        {"FHRSEstablishment": {"EstablishmentCollection": {}}},  # Missing EstablishmentDetail
        {"FHRSEstablishment": {}},  # Missing EstablishmentCollection
        {}  # Missing FHRSEstablishment
    ]
    
    for api_data in malformed_inputs:
        updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
        assert new_count == 0, f"Should handle malformed data: {api_data}"
        assert len(updated_data) == 1, "Master data should remain intact"

def test_process_and_update_master_data_multiple_new_records():
    """
    Test that process_and_update_master_data correctly adds multiple new records.
    
    Behavior: All new FHRSIDs should be added to master data.
    """
    master_data = [{"FHRSID": "1", "BusinessName": "Existing"}]
    api_data = {
        "FHRSEstablishment": {
            "EstablishmentCollection": {
                "EstablishmentDetail": [
                    {"FHRSID": "2", "BusinessName": "New 1"},
                    {"FHRSID": "3", "BusinessName": "New 2"},
                    {"FHRSID": "4", "BusinessName": "New 3"}
                ]
            }
        }
    }
    
    with patch('data_processing.datetime') as mock_datetime:
        mock_datetime.now.return_value.strftime.return_value = "2024-01-01"
        updated_data, new_count = process_and_update_master_data(list(master_data), api_data)
    
    assert new_count == 3, "Should add all new records"
    assert len(updated_data) == 4, "Master data should contain all records"
    
    # Verify all new records have required fields
    new_fhrsids = {"2", "3", "4"}
    for record in updated_data:
        if record["FHRSID"] in new_fhrsids:
            assert record["manual_review"] == "not reviewed"
            assert record["first_seen"] == "2024-01-01"