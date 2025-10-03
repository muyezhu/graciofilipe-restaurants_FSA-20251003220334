import json
import streamlit as st
from datetime import datetime
from typing import List, Dict, Any, Tuple
import pandas as pd

from bq_utils import load_table_from_bigquery

def load_master_data_from_bq(project_id: str, dataset_id: str, table_id: str) -> List[Dict[str, Any]]:
    """
    Loads master restaurant data from a BigQuery table.

    Args:
        project_id: The Google Cloud project ID.
        dataset_id: The BigQuery dataset ID.
        table_id: The BigQuery table ID.

    Returns:
        A list of dictionaries representing the master restaurant data.
        Returns an empty list on failure.
    """
    if not all([project_id, dataset_id, table_id]):
        st.info("BigQuery table details are incomplete. Starting with an empty master restaurant list.")
        return []

    master_df = load_table_from_bigquery(project_id, dataset_id, table_id)

    if master_df.empty:
        st.warning(f"Failed to load master restaurant data from BigQuery table {project_id}.{dataset_id}.{table_id}, or the table is empty. Proceeding with an empty list.")
        return []

    # Convert DataFrame to list of dictionaries
    # Replace NaN with None for JSON compatibility
    master_df = master_df.where(pd.notna(master_df), None)
    master_data = master_df.to_dict('records')

    st.success(f"Successfully loaded {len(master_data)} records from BigQuery.")

    for restaurant in master_data:
        if isinstance(restaurant, dict) and restaurant.get("manual_review") is None:
            restaurant["manual_review"] = "not reviewed"
            
    return master_data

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

    # FHRSID in BigQuery might be integer, ensure consistency
    existing_fhrsid_set = {str(est['FHRSID']) for est in master_data if isinstance(est, dict) and 'FHRSID' in est}
    today_date = datetime.now().strftime("%Y-%m-%d")
    new_restaurants_added_count = 0

    for api_establishment in api_establishments:
        if isinstance(api_establishment, dict) and 'FHRSID' in api_establishment:
            # API FHRSID is usually integer, convert to string for comparison
            if str(api_establishment['FHRSID']) not in existing_fhrsid_set:
                api_establishment['first_seen'] = today_date
                api_establishment['manual_review'] = "not reviewed"
                master_data.append(api_establishment)
                existing_fhrsid_set.add(str(api_establishment['FHRSID']))
                new_restaurants_added_count += 1
    
    st.success(f"Processed API response. Added {new_restaurants_added_count} new restaurant records. Total unique records: {len(master_data)}")
    return master_data, new_restaurants_added_count