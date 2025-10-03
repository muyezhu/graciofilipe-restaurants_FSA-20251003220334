import json
import streamlit as st
from datetime import datetime
from typing import List, Dict, Any, Callable, Tuple, Optional
import pandas as pd

def load_json_from_local_file_path(uri: str) -> Optional[Dict[str, Any]]:
    """
    Loads a JSON file from a local file path.

    Args:
        uri: The local file path of the JSON file (e.g., "/path/to/file.json").

    Returns:
        A dictionary loaded from the JSON file, or None if an error occurs.
    """
    try:
        with open(uri, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        st.error(f"Error: Local file not found at {uri}")
        return None
    except json.JSONDecodeError as e:
        st.error(f"Error decoding JSON from local file {uri}: {e}")
        return None
    except Exception as e:
        st.error(f"Error reading local file {uri}: {e}")
        return None

def load_master_data(uri: str, load_json_func: Callable[[str], Any]) -> List[Dict[str, Any]]:
    """
    Loads master restaurant data from a given URI using a provided loading function.

    Args:
        uri: The URI of the JSON file (GCS or local).
        load_json_func: The function to use for loading JSON from the URI.

    Returns:
        A list of dictionaries representing the master restaurant data. Returns an empty list on failure.
    """
    if not uri:
        st.info("No master restaurant data URI provided. Starting with empty master restaurant data.")
        return []

    loaded_data = load_json_func(uri)

    if loaded_data is None:
        st.warning(f"Failed to load master restaurant data from {uri} (or it was empty/invalid). Proceeding with empty master restaurant data.")
        return []
    
    if isinstance(loaded_data, list):
        if loaded_data:
            st.success(f"Successfully loaded master restaurant data with {len(loaded_data)} records from {uri}.")
        else:
            st.warning(f"Master restaurant data loaded from {uri}, but it's empty.")
    if isinstance(loaded_data, list):
        for restaurant in loaded_data:
            if isinstance(restaurant, dict) and restaurant.get("manual_review") is None:
                restaurant["manual_review"] = "not reviewed"
        return loaded_data
    else:
        st.warning(f"Data loaded from {uri} is not in the expected list format. Type found: {type(loaded_data)}. Proceeding with empty master restaurant data.")
        return []

def process_and_update_master_data(master_data: List[Dict[str, Any]], api_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    """
    Processes API data and updates the master list of restaurants.

    Args:
        master_data: The current list of master restaurant data.
        api_data: The raw JSON data (as a dict) from the API.

    Returns:
        A tuple containing the updated master_data list and the count of new restaurants added.
    """
    api_establishments = api_data.get('FHRSEstablishment', {}).get('EstablishmentCollection', {}).get('EstablishmentDetail', [])
    
    if api_establishments is None: 
        api_establishments = []
        st.warning("No 'EstablishmentDetail' found in API response or it was None. No new establishments from API to process.")
    elif not api_establishments: 
         st.info("API response contained no establishments in 'EstablishmentDetail'.")

    existing_fhrsid_set = {est['FHRSID'] for est in master_data if isinstance(est, dict) and 'FHRSID' in est}
    today_date = datetime.now().strftime("%Y-%m-%d")
    new_restaurants_added_count = 0

    for api_establishment in api_establishments:
        if isinstance(api_establishment, dict) and 'FHRSID' in api_establishment:
            if api_establishment['FHRSID'] not in existing_fhrsid_set:
                api_establishment['first_seen'] = today_date
                api_establishment['manual_review'] = "not reviewed"
                master_data.append(api_establishment)
                existing_fhrsid_set.add(api_establishment['FHRSID'])
                new_restaurants_added_count += 1
    
    st.success(f"Processed API response. Added {new_restaurants_added_count} new restaurant records. Total unique records: {len(master_data)}")
    return master_data, new_restaurants_added_count

def load_master_data_from_bigquery(project_id: str, dataset_id: str, table_id: str) -> List[Dict[str, Any]]:
    """
    Loads master restaurant data from a BigQuery table.
    
    Args:
        project_id: The Google Cloud project ID.
        dataset_id: The BigQuery dataset ID.
        table_id: The BigQuery table ID.
    
    Returns:
        A list of dictionaries representing the master restaurant data.
        Returns an empty list on failure or if table is empty.
    """
    from bq_utils import read_master_data_from_bigquery
    
    # Read the data from BigQuery
    df = read_master_data_from_bigquery(project_id, dataset_id, table_id)
    
    if df.empty:
        return []
    
    # Convert DataFrame to list of dictionaries
    master_data = df.to_dict('records')
    
    # Ensure manual_review field is set for all records
    for restaurant in master_data:
        if restaurant.get("manual_review") is None:
            restaurant["manual_review"] = "not reviewed"
    
    return master_data

def process_and_update_master_data_with_df(master_df: pd.DataFrame, api_data: Dict[str, Any]) -> Tuple[pd.DataFrame, int]:
    """
    Processes API data and updates the master DataFrame of restaurants.
    
    Args:
        master_df: The current DataFrame of master restaurant data.
        api_data: The raw JSON data (as a dict) from the API.
    
    Returns:
        A tuple containing the updated master_df DataFrame and the count of new restaurants added.
    """
    api_establishments = api_data.get('FHRSEstablishment', {}).get('EstablishmentCollection', {}).get('EstablishmentDetail', [])
    
    if api_establishments is None: 
        api_establishments = []
        st.warning("No 'EstablishmentDetail' found in API response or it was None. No new establishments from API to process.")
    elif not api_establishments: 
        st.info("API response contained no establishments in 'EstablishmentDetail'.")
    
    # Get existing FHRSID set from DataFrame
    existing_fhrsid_set = set()
    if not master_df.empty and 'FHRSID' in master_df.columns:
        existing_fhrsid_set = set(master_df['FHRSID'].astype(str).tolist())
    
    today_date = datetime.now().strftime("%Y-%m-%d")
    new_restaurants = []
    
    for api_establishment in api_establishments:
        if isinstance(api_establishment, dict) and 'FHRSID' in api_establishment:
            if str(api_establishment['FHRSID']) not in existing_fhrsid_set:
                api_establishment['first_seen'] = today_date
                api_establishment['manual_review'] = "not reviewed"
                new_restaurants.append(api_establishment)
                existing_fhrsid_set.add(str(api_establishment['FHRSID']))
    
    new_restaurants_added_count = len(new_restaurants)
    
    # If we have new restaurants, add them to the DataFrame
    if new_restaurants:
        new_df = pd.json_normalize(new_restaurants, sep='.')
        if master_df.empty:
            master_df = new_df
        else:
            master_df = pd.concat([master_df, new_df], ignore_index=True)
    
    st.success(f"Processed API response. Added {new_restaurants_added_count} new restaurant records. Total unique records: {len(master_df)}")
    return master_df, new_restaurants_added_count
