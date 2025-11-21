# Standard Library
import time
from datetime import datetime
from typing import List, Dict, Any

# Third-party
import pandas as pd
import streamlit as st
from google.cloud import bigquery

# Local Modules
from api_client import fetch_api_data
from bq_utils import (
    sanitize_column_name,
    write_to_bigquery,
    read_from_bigquery,
    update_manual_review,
    BigQueryExecutionError,
)
from data_processing import load_master_data_from_bq, process_and_update_master_data
from gcs_utils import upload_to_gcs

def display_data(data_to_display: List[Dict[str, Any]]):
    """
    Displays the given data using Streamlit, primarily as a Pandas DataFrame.

    Args:
        data_to_display: A list of dictionaries to display.
    """
    try:
        if not data_to_display:
            st.warning("No restaurant data to display.")
            return

        valid_items_for_df = [item for item in data_to_display if isinstance(item, dict)]
        
        if not valid_items_for_df:
            st.warning("Data contains no dictionary items, cannot display as table.")
        elif len(valid_items_for_df) < len(data_to_display):
            st.warning(f"Some items were not dictionaries and were excluded. Displaying {len(valid_items_for_df)} records.")
        
        if valid_items_for_df:
            df = pd.json_normalize(valid_items_for_df)
            st.dataframe(df)
        
    except Exception as e: 
        st.error(f"Error displaying DataFrame: {e}")
        st.info("Attempting to show raw data as JSON.")
        try:
            st.json(data_to_display)
        except Exception as json_e:
            st.error(f"Could not display data as JSON: {json_e}")

def _validate_fhrsid_inputs(fhrsid_input_str: str, bq_table_lookup_input_str: str):
    """
    Validates FHRSID and BigQuery table string inputs.
    """
    if not bq_table_lookup_input_str:
        return None, None, None, None, "BigQuery Table Path is required."

    try:
        project_id, dataset_id, table_id = bq_table_lookup_input_str.split('.')
        if not project_id or not dataset_id or not table_id:
            return None, None, None, None, "Invalid BigQuery Table Path format. Each part of 'project.dataset.table' must be non-empty."
    except ValueError:
        return None, None, None, None, "Invalid BigQuery Table Path format. Expected 'project.dataset.table'."

    if not fhrsid_input_str:
        return None, None, None, None, "Please enter one or more FHRSIDs."

    fhrsid_list_requested = [fhrsid.strip() for fhrsid in fhrsid_input_str.split(',') if fhrsid.strip()]
    if not fhrsid_list_requested:
        return None, None, None, None, "Please enter valid FHRSIDs. The list is empty after stripping whitespace."

    fhrsid_list_validated_strings = []
    for f_id_str in fhrsid_list_requested:
        try:
            int(f_id_str)
            fhrsid_list_validated_strings.append(f_id_str)
        except ValueError:
            return None, None, None, None, f"Invalid FHRSID: '{f_id_str}' is not a valid number."

    if not fhrsid_list_validated_strings:
        return None, None, None, None, "No valid FHRSIDs provided after validation."

    return project_id, dataset_id, table_id, fhrsid_list_validated_strings, None


def _fetch_and_process_fhrsid_data(fhrsid_list_validated_strings: List[str], project_id: str, dataset_id: str, table_id: str, read_from_bq_func):
    """
    Fetches data from BigQuery using the provided function and processes the result.
    """
    try:
        final_df = read_from_bq_func(fhrsid_list_validated_strings, project_id, dataset_id, table_id)
        
        if final_df is not None and not final_df.empty:
            if 'fhrsid' not in final_df.columns:
                return final_df, [], "FHRSID column ('fhrsid') missing in returned data."
            successful_fhrsids = final_df['fhrsid'].astype(str).unique().tolist()
            return final_df, successful_fhrsids, None
        return pd.DataFrame(), [], None

    except BigQueryExecutionError as e:
        error_message = f"BigQuery error during lookup: {e}"
        return None, [], error_message
    except Exception as e:
        error_message = f"An unexpected error occurred during BigQuery lookup: {e}"
        return None, [], error_message


def fhrsid_lookup_logic(fhrsid_input_str: str, bq_table_lookup_input_str: str, st_object, read_from_bq_func):
    """
    Handles the logic for the FHRSID lookup.
    """
    st_object.session_state.fhrsid_df = pd.DataFrame()
    st_object.session_state.successful_fhrsids = []

    project_id, dataset_id, table_id, fhrsid_list, error_msg = _validate_fhrsid_inputs(fhrsid_input_str, bq_table_lookup_input_str)
    if error_msg:
        st_object.error(error_msg)
        return

    st_object.info(f"Attempting to retrieve data for {len(fhrsid_list)} FHRSID(s).")
    final_df, successful_fhrsids, message = _fetch_and_process_fhrsid_data(fhrsid_list, project_id, dataset_id, table_id, read_from_bq_func)

    if message:
        if "error" in message.lower():
            st_object.error(message)
        else:
            st_object.warning(message)

    st_object.session_state.fhrsid_df = final_df if final_df is not None else pd.DataFrame()
    st_object.session_state.successful_fhrsids = successful_fhrsids

    if successful_fhrsids:
        st_object.success(f"Data found for FHRSIDs: {', '.join(successful_fhrsids)}")

    failed_fhrsids = [f_id for f_id in fhrsid_list if f_id not in successful_fhrsids]
    if failed_fhrsids:
        st_object.warning(f"No data found for FHRSIDs: {', '.join(failed_fhrsids)}.")

def _parse_coordinates(coordinate_pairs_str: str) -> List[tuple[float, float]]:
    """
    Parses a string of coordinate pairs into a list of (lon, lat) tuples.
    """
    valid_coords = []
    for i, line in enumerate(coordinate_pairs_str.strip().split('\n')):
        line = line.strip()
        if not line:
            continue
        try:
            lon_str, lat_str = line.split(',')
            valid_coords.append((float(lon_str.strip()), float(lat_str.strip())))
        except ValueError:
            st.error(f"Error parsing coordinate line {i+1}: '{line}'. Skipping.")
    return valid_coords

def _fetch_data_for_all_coordinates(valid_coords: List[tuple[float, float]], max_results: int) -> List[Dict[str, Any]]:
    """
    Fetches API data for all valid coordinates.
    """
    all_api_establishments = []
    st.info(f"Found {len(valid_coords)} valid coordinate pairs. Fetching data...")
    for lon, lat in valid_coords:
        api_response = fetch_api_data(lon, lat, max_results)
        time.sleep(4)
        
        if api_response:
            establishments = api_response.get('FHRSEstablishment', {}).get('EstablishmentCollection', {}).get('EstablishmentDetail', [])
            if establishments:
                all_api_establishments.extend(establishments)
                if len(establishments) == max_results:
                    st.warning(f"API returned max results for ({lon}, {lat}). Results may be capped.")
    return all_api_establishments

def _handle_gcs_uploads(api_data: Dict[str, Any], gcs_destination_uri_str: str):
    """
    Handles uploading API response to GCS.
    """
    if gcs_destination_uri_str:
        current_date = datetime.now().strftime("%Y-%m-%d")
        api_filename = f"api_response_{current_date}.json"
        gcs_path = f"{gcs_destination_uri_str.rstrip('/')}/{api_filename}"
        if upload_to_gcs(data=api_data, destination_uri=gcs_path):
            st.success(f"Successfully uploaded raw API response to {gcs_path}")

def _write_data_to_bigquery(master_restaurant_data: List[Dict[str, Any]], bq_full_path_str: str):
    """
    Prepares and writes master restaurant data to BigQuery.
    """
    if not master_restaurant_data:
        st.warning("Master data is empty. Skipping BigQuery write.")
        return

    df_to_load = pd.json_normalize([item for item in master_restaurant_data if isinstance(item, dict)])
    if df_to_load.empty:
        st.warning("No valid records to write to BigQuery.")
        return

    try:
        project_id, dataset_id, table_id = bq_full_path_str.split('.')
        
        columns_to_select = [col for col in [
            'FHRSID', 'BusinessName','AddressLine1', 'AddressLine2', 'AddressLine3', 'PostCode',
            'RatingValue', 'RatingKey', 'RatingDate', 'LocalAuthorityName', 'Scores.Hygiene', 
            'Scores.Structural', 'Scores.ConfidenceInManagement', 'SchemeType', 'NewRatingPending',
            'Geocode.Latitude', 'Geocode.Longitude', 'first_seen', 'manual_review', 'gemini_insights'
        ] if col in df_to_load.columns]

        if not columns_to_select:
            st.warning("No relevant columns found for BigQuery. Skipping write.")
            return

        bq_schema = [
            bigquery.SchemaField(sanitize_column_name(col), 'STRING' if 'rating' in col.lower() else 'FLOAT' if 'geocode' in col.lower() else 'INTEGER' if 'hygiene' in col.lower() else 'BOOLEAN' if 'pending' in col.lower() else 'DATE' if 'seen' in col.lower() else 'STRING')
            for col in columns_to_select
        ]
        
        # A more robust schema definition
        final_schema = []
        possible_schema = {
            'FHRSID': 'STRING', 'BusinessName': 'STRING', 'AddressLine1': 'STRING', 
            'AddressLine2': 'STRING', 'AddressLine3': 'STRING', 'PostCode': 'STRING',
            'RatingValue': 'STRING', 'RatingKey': 'STRING', 'RatingDate': 'STRING', 
            'LocalAuthorityName': 'STRING', 'Scores.Hygiene': 'INTEGER', 'Scores.Structural': 'STRING',
            'Scores.ConfidenceInManagement': 'STRING', 'SchemeType': 'STRING', 'NewRatingPending': 'BOOLEAN',
            'Geocode.Latitude': 'FLOAT', 'Geocode.Longitude': 'FLOAT', 'first_seen': 'DATE',
            'manual_review': 'STRING', 'gemini_insights': 'STRING'
        }
        for col in columns_to_select:
            col_type = possible_schema.get(col, 'STRING')
            final_schema.append(bigquery.SchemaField(sanitize_column_name(col), col_type))


        if 'Scores.Hygiene' in df_to_load.columns:
            df_to_load['Scores.Hygiene'] = pd.to_numeric(df_to_load['Scores.Hygiene'], errors='coerce').astype('Int64')
        
        write_to_bigquery(df_to_load, project_id, dataset_id, table_id, columns_to_select, final_schema)

    except ValueError:
        st.error(f"Invalid BigQuery Table Path format: '{bq_full_path_str}'.")
    except Exception as e:
        st.error(f"An unexpected error occurred during BigQuery write: {e}")

def handle_fetch_data_action(
    coordinate_pairs_str: str,
    max_results: int,
    gcs_destination_uri_str: str,
    bq_master_table_path_str: str
):
    """
    Handles the core logic of fetching, processing, and saving data.
    """
    valid_coords = _parse_coordinates(coordinate_pairs_str)
    if not valid_coords:
        st.error("No valid coordinates provided.")
        st.stop()

    all_api_establishments = _fetch_data_for_all_coordinates(valid_coords, max_results)
    if not all_api_establishments:
        st.info("No new establishments found from API calls.")
        st.stop()

    combined_api_data = {'FHRSEstablishment': {'EstablishmentCollection': {'EstablishmentDetail': all_api_establishments}}}

    master_restaurant_data = []
    if bq_master_table_path_str:
        try:
            project_id, dataset_id, table_id = bq_master_table_path_str.split('.')
            master_restaurant_data = load_master_data_from_bq(project_id, dataset_id, table_id)
        except ValueError:
            st.error(f"Invalid BigQuery Master Table Path: '{bq_master_table_path_str}'.")
            st.stop()
    else:
        st.info("No BigQuery master table provided. Starting with an empty list.")

    master_restaurant_data, _ = process_and_update_master_data(master_restaurant_data, combined_api_data)

    _handle_gcs_uploads(combined_api_data, gcs_destination_uri_str)
    
    display_data(master_restaurant_data)

    if all_api_establishments:
        _write_data_to_bigquery(master_restaurant_data, bq_master_table_path_str)

def main_ui():
    st.title("Food Standards Agency API Explorer")

    if 'fhrsid_df' not in st.session_state:
        st.session_state.fhrsid_df = pd.DataFrame()
    if 'successful_fhrsids' not in st.session_state:
        st.session_state.successful_fhrsids = []
    if 'fhrsid_input_str_ui' not in st.session_state:
        st.session_state.fhrsid_input_str_ui = ""
    if 'bq_table_lookup_input_str_ui' not in st.session_state:
        st.session_state.bq_table_lookup_input_str_ui = ""

    app_mode = st.radio("Choose an action:", ("Fetch API Data", "FHRSID Lookup"))

    if app_mode == "Fetch API Data":
        st.session_state.fhrsid_df = pd.DataFrame()
        st.session_state.successful_fhrsids = []
        st.subheader("Fetch API Data and Update Master List")
        coordinate_pairs_input = st.text_area("Enter longitude,latitude pairs (one per line):")
        max_results_input_ui = st.number_input("Max Results per API Call", min_value=1, max_value=5000, value=200)
        gcs_destination_uri_ui = st.text_input("GCS destination for raw API scans (e.g., gs://bucket/scans/)")
        bq_master_table_path_ui = st.text_input("BigQuery Master Table Path (project.dataset.table)")

        if st.button("Fetch Data"):
            handle_fetch_data_action(
                coordinate_pairs_str=coordinate_pairs_input,
                max_results=max_results_input_ui,
                gcs_destination_uri_str=gcs_destination_uri_ui,
                bq_master_table_path_str=bq_master_table_path_ui
            )
    elif app_mode == "FHRSID Lookup":
        st.subheader("FHRSID Lookup")
        st.session_state.fhrsid_input_str_ui = st.text_input("Enter FHRSIDs (comma-separated):", value=st.session_state.fhrsid_input_str_ui)
        st.session_state.bq_table_lookup_input_str_ui = st.text_input("BigQuery Table for Lookup (project.dataset.table):", value=st.session_state.bq_table_lookup_input_str_ui)

        if st.button("Lookup FHRSIDs"):
            fhrsid_lookup_logic(st.session_state.fhrsid_input_str_ui, st.session_state.bq_table_lookup_input_str_ui, st, read_from_bigquery)

        if not st.session_state.fhrsid_df.empty:
            st.dataframe(st.session_state.fhrsid_df)
            st.subheader("Update Manual Review")
            
            selected_fhrsids = st.multiselect("Select FHRSID(s) to update:", options=st.session_state.successful_fhrsids)
            if selected_fhrsids:
                manual_review_input = st.text_input("New Manual Review Value:")
                if st.button("Update Manual Review"):
                    if not st.session_state.bq_table_lookup_input_str_ui or not manual_review_input.strip():
                        st.error("BigQuery Table Path and Manual Review Value are required.")
                    else:
                        try:
                            project_id, dataset_id, table_id = st.session_state.bq_table_lookup_input_str_ui.split('.')
                            if update_manual_review(selected_fhrsids, manual_review_input, project_id, dataset_id, table_id):
                                st.success("Manual review updated successfully.")
                                # Refresh data locally
                                mask = st.session_state.fhrsid_df['fhrsid'].isin(selected_fhrsids)
                                st.session_state.fhrsid_df.loc[mask, 'manual_review'] = manual_review_input
                                st.rerun()
                        except ValueError:
                            st.error("Invalid BigQuery Table Path format.")
                        except Exception as e:
                            st.error(f"An error occurred during update: {e}")

if __name__ == "__main__":
    main_ui()