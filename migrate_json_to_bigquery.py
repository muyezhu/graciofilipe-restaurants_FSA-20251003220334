#!/usr/bin/env python3
"""
Migration script to load existing FSA master JSON data into BigQuery table.

This script helps migrate from the old JSON-based storage (in GCS or local file)
to the new BigQuery table-based storage for the master restaurant data.

Usage:
    python migrate_json_to_bigquery.py \
        --json-source gs://bucket/fsa_master.json \
        --bq-destination project.dataset.table
    
    OR for local file:
    
    python migrate_json_to_bigquery.py \
        --json-source /path/to/fsa_master.json \
        --bq-destination project.dataset.table
"""

import argparse
import json
import sys
from typing import List, Dict, Any

import pandas as pd
from google.cloud import bigquery

# Import our existing utilities
from gcs_utils import load_json_from_gcs
from data_processing import load_json_from_local_file_path
from bq_utils import sanitize_column_name, upsert_master_data_to_bigquery


def load_json_data(source_path: str) -> List[Dict[str, Any]]:
    """
    Load JSON data from either GCS or local file.
    
    Args:
        source_path: Path to JSON file (gs:// for GCS, otherwise local)
    
    Returns:
        List of restaurant dictionaries
    """
    print(f"Loading data from: {source_path}")
    
    if source_path.startswith("gs://"):
        data = load_json_from_gcs(source_path)
    else:
        data = load_json_from_local_file_path(source_path)
    
    if data is None:
        raise ValueError(f"Failed to load data from {source_path}")
    
    # Ensure it's a list
    if not isinstance(data, list):
        raise ValueError(f"Expected list data, got {type(data)}")
    
    print(f"Loaded {len(data)} restaurant records")
    return data


def get_bq_columns_and_schema():
    """
    Returns the standard columns and schema for BigQuery restaurant tables.
    """
    columns_to_select = [
        'FHRSID', 'BusinessName','AddressLine1', 'AddressLine2', 'AddressLine3', 'PostCode',
        'RatingValue', 'RatingKey', 'RatingDate', 'LocalAuthorityName',
        'Scores.Hygiene', 'Scores.Structural',
        'Scores.ConfidenceInManagement', 'SchemeType', 'NewRatingPending',
        'Geocode.Latitude', 'Geocode.Longitude', 'first_seen', 'manual_review', 'gemini_insights'
    ]
    
    bq_schema = [
        bigquery.SchemaField(sanitize_column_name('FHRSID'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('BusinessName'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('AddressLine1'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('AddressLine2'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('AddressLine3'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('PostCode'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('RatingValue'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('RatingKey'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('RatingDate'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('LocalAuthorityName'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('Scores.Hygiene'), 'INTEGER'),
        bigquery.SchemaField(sanitize_column_name('Scores.Structural'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('Scores.ConfidenceInManagement'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('SchemeType'), 'STRING'),
        bigquery.SchemaField(sanitize_column_name('NewRatingPending'), 'BOOLEAN'),
        bigquery.SchemaField(sanitize_column_name('Geocode.Longitude'), 'FLOAT'),
        bigquery.SchemaField(sanitize_column_name('Geocode.Latitude'), 'FLOAT'),
        bigquery.SchemaField(sanitize_column_name('first_seen'), 'DATE'),
        bigquery.SchemaField(sanitize_column_name("manual_review"), "STRING", mode="NULLABLE"),
        bigquery.SchemaField(sanitize_column_name('gemini_insights'), 'STRING', mode='NULLABLE')
    ]
    
    return columns_to_select, bq_schema


def migrate_to_bigquery(json_data: List[Dict[str, Any]], bq_destination: str) -> bool:
    """
    Migrate JSON data to BigQuery table.
    
    Args:
        json_data: List of restaurant dictionaries
        bq_destination: BigQuery table path (project.dataset.table)
    
    Returns:
        True if successful, False otherwise
    """
    # Parse BigQuery destination
    parts = bq_destination.split('.')
    if len(parts) != 3:
        print(f"Error: Invalid BigQuery destination format: {bq_destination}")
        print("Expected format: project.dataset.table")
        return False
    
    project_id, dataset_id, table_id = parts
    
    # Convert to DataFrame
    print("Converting data to DataFrame...")
    df = pd.json_normalize(json_data, sep='.')
    
    if df.empty:
        print("Error: DataFrame is empty after conversion")
        return False
    
    print(f"DataFrame shape: {df.shape}")
    
    # Get columns and schema
    columns_to_select, bq_schema = get_bq_columns_and_schema()
    
    # Filter columns to those present in the DataFrame
    available_columns = [col for col in columns_to_select if col in df.columns]
    missing_columns = [col for col in columns_to_select if col not in df.columns]
    
    if missing_columns:
        print(f"Warning: The following columns are not in the source data: {missing_columns}")
    
    if not available_columns:
        print("Error: No matching columns found in the data")
        return False
    
    print(f"Using {len(available_columns)} columns for migration")
    
    # Filter schema to match available columns
    sanitized_available = {sanitize_column_name(col) for col in available_columns}
    bq_schema_filtered = [field for field in bq_schema if field.name in sanitized_available]
    
    # Prepare data types
    if 'first_seen' in df.columns:
        df['first_seen'] = pd.to_datetime(df['first_seen'], errors='coerce')
    
    if 'Scores.Hygiene' in df.columns:
        df['Scores.Hygiene'] = pd.to_numeric(df['Scores.Hygiene'], errors='coerce').astype('Int64')
    
    # Ensure manual_review field exists
    if 'manual_review' not in df.columns:
        df['manual_review'] = 'not reviewed'
    
    # Perform the migration using upsert
    print(f"Migrating data to BigQuery table: {bq_destination}")
    print("This will create the table if it doesn't exist, or update existing records based on FHRSID...")
    
    # Note: We need to temporarily disable streamlit output for the migration
    import streamlit as st
    
    # Create a mock streamlit module to suppress output during migration
    class MockStreamlit:
        def info(self, msg):
            print(f"INFO: {msg}")
        
        def success(self, msg):
            print(f"SUCCESS: {msg}")
        
        def warning(self, msg):
            print(f"WARNING: {msg}")
        
        def error(self, msg):
            print(f"ERROR: {msg}")
    
    # Replace streamlit temporarily
    original_st = st
    import bq_utils
    bq_utils.st = MockStreamlit()
    
    try:
        success = upsert_master_data_to_bigquery(
            df,
            project_id,
            dataset_id,
            table_id,
            available_columns,
            bq_schema_filtered
        )
        
        if success:
            print(f"\nSuccessfully migrated {len(df)} records to {bq_destination}")
            
            # Show some statistics
            print("\nMigration Statistics:")
            print(f"  Total records: {len(df)}")
            if 'FHRSID' in df.columns:
                print(f"  Unique FHRSIDs: {df['FHRSID'].nunique()}")
            if 'first_seen' in df.columns:
                print(f"  Date range: {df['first_seen'].min()} to {df['first_seen'].max()}")
            if 'manual_review' in df.columns:
                review_counts = df['manual_review'].value_counts()
                print("  Manual review status:")
                for status, count in review_counts.items():
                    print(f"    {status}: {count}")
        else:
            print("\nMigration failed. Please check the error messages above.")
        
        return success
        
    finally:
        # Restore original streamlit
        bq_utils.st = original_st


def main():
    parser = argparse.ArgumentParser(
        description='Migrate FSA master JSON data to BigQuery table',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    parser.add_argument(
        '--json-source',
        required=True,
        help='Path to source JSON file (gs:// for GCS, otherwise local path)'
    )
    
    parser.add_argument(
        '--bq-destination',
        required=True,
        help='BigQuery destination table (format: project.dataset.table)'
    )
    
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Perform a dry run without actually writing to BigQuery'
    )
    
    args = parser.parse_args()
    
    try:
        # Load the JSON data
        json_data = load_json_data(args.json_source)
        
        if args.dry_run:
            print("\nDRY RUN MODE - No data will be written to BigQuery")
            print(f"Would migrate {len(json_data)} records to {args.bq_destination}")
            
            # Show sample of data
            if json_data:
                print("\nSample record:")
                sample = json_data[0]
                for key, value in list(sample.items())[:10]:
                    print(f"  {key}: {value}")
                if len(sample) > 10:
                    print(f"  ... and {len(sample) - 10} more fields")
            
            return 0
        
        # Perform the migration
        success = migrate_to_bigquery(json_data, args.bq_destination)
        
        return 0 if success else 1
        
    except Exception as e:
        print(f"Error during migration: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())