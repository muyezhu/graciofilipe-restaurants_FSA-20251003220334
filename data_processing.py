import json
import streamlit as st
from datetime import datetime
from typing import List, Dict, Any, Callable, Tuple, Optional, Set
from bq_utils import ORIGINAL_COLUMNS_TO_KEEP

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

def _normalize_fhrsid(value: Any) -> str:
    """
    Canonicalize FHRSID to a string so that numerically equivalent values match.
    Examples:
      102 -> "102"
      102.0 -> "102"
      "102.0" -> "102"
      "ABC-123" -> "ABC-123"
    """
    try:
        f = float(value)
        if float(f).is_integer():
            return str(int(f))
        return str(value).strip()
    except (TypeError, ValueError):
        return str(value).strip()

def process_and_update_master_data(api_data: Dict[str, Any], existing_fhrsid_set: Set[str]) -> List[Dict[str, Any]]:
    """
    Processes API data, filters out existing establishments, and prepares new ones for insertion.

    Args:
        api_data: The raw JSON data (as a dict) from the API.
        existing_fhrsid_set: A set of FHRSIDs that are already in the master BigQuery table.

    Returns:
        A list of newly added restaurant dictionaries, ready for insertion.
    """
    api_establishments = api_data.get('FHRSEstablishment', {}).get('EstablishmentCollection', {}).get('EstablishmentDetail', [])
    
    if api_establishments is None: 
        api_establishments = []
        st.warning("No 'EstablishmentDetail' found in API response or it was None. No new establishments from API to process.")
    elif not api_establishments: 
         st.info("API response contained no establishments in 'EstablishmentDetail'.")

    today_date = datetime.now().strftime("%Y-%m-%d")
    newly_added_restaurants: List[Dict[str, Any]] = []

    # Normalize existing IDs once for consistent comparisons
    existing_norm = { _normalize_fhrsid(x) for x in existing_fhrsid_set }
    seen_in_batch: Set[str] = set()

    for api_establishment in api_establishments:
        if isinstance(api_establishment, dict) and 'FHRSID' in api_establishment:
            fhrsid_norm = _normalize_fhrsid(api_establishment['FHRSID'])
            api_establishment['FHRSID'] = fhrsid_norm

            # Skip if already in BigQuery or already seen in this API batch
            if fhrsid_norm in existing_norm or fhrsid_norm in seen_in_batch:
                continue

            seen_in_batch.add(fhrsid_norm)
            api_establishment['first_seen'] = today_date
            api_establishment['manual_review'] = "not reviewed"

            processed_establishment = {key: api_establishment.get(key) for key in ORIGINAL_COLUMNS_TO_KEEP}
            newly_added_restaurants.append(processed_establishment)
    
    count_new_restaurants = len(newly_added_restaurants)
    if count_new_restaurants > 0:
        st.success(f"Processed API response. Identified {count_new_restaurants} new restaurant records to be added.")
    else:
        st.info("Processed API response. No new restaurant records identified.")

    return newly_added_restaurants
