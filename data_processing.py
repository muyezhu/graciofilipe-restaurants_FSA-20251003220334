import json
from datetime import datetime
from typing import List, Dict, Any, Callable, Tuple, Optional

import pandas as pd
import streamlit as st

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

def load_master_data_from_bigquery(
    table_path: str,
    load_dataframe_func: Callable[[str], Optional[pd.DataFrame]]
) -> List[Dict[str, Any]]:
    """Load master restaurant data from a BigQuery table.

    Args:
        table_path: Fully qualified BigQuery table name (``project.dataset.table``).
        load_dataframe_func: Callable that retrieves the table as a pandas ``DataFrame``.

    Returns:
        A list of dictionaries representing the master restaurant data. Returns an
        empty list on failure.
    """

    if not table_path:
        st.info("No master restaurant BigQuery table provided. Starting with empty master restaurant data.")
        return []

    try:
        dataframe = load_dataframe_func(table_path)
    except Exception as exc:  # pragma: no cover - display handled via Streamlit
        st.warning(
            f"Failed to load master restaurant data from BigQuery table {table_path}: {exc}. "
            "Proceeding with empty master restaurant data."
        )
        return []

    if dataframe is None or dataframe.empty:
        st.warning(
            f"Master restaurant data loaded from BigQuery table {table_path}, but it was empty."
        )
        return []

    if not isinstance(dataframe, pd.DataFrame):
        st.warning(
            f"Data loaded from BigQuery table {table_path} was not a pandas DataFrame. "
            "Proceeding with empty master restaurant data."
        )
        return []

    dataframe = dataframe.where(pd.notna(dataframe), None)
    loaded_data = dataframe.to_dict(orient="records")
    st.success(
        f"Successfully loaded master restaurant data with {len(loaded_data)} records from {table_path}."
    )

    for restaurant in loaded_data:
        if isinstance(restaurant, dict):
            if restaurant.get("manual_review") is None:
                restaurant["manual_review"] = "not reviewed"

            keys_to_remove = [key for key, value in restaurant.items() if value is None]
            for key in keys_to_remove:
                if key != "manual_review":
                    restaurant.pop(key, None)

    return loaded_data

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
