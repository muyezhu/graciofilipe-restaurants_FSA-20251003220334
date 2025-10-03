# Food Standards Agency API Explorer

This application allows users to fetch data from the Food Standards Agency (FSA) API based on geographical coordinates and maintain a master list of restaurants in BigQuery.

## Key Features

### Data Fetching
- Input **longitude** and **latitude** coordinate pairs to fetch restaurant data from the FSA API
- Batch processing of multiple coordinate pairs
- Configurable maximum results per API call

### Master Data Management
- **BigQuery Integration**: Master restaurant list is now stored in BigQuery tables instead of JSON files
- **Automatic Deduplication**: New restaurants are automatically added to the master list based on FHRSID
- **Upsert Operations**: Updates existing records and inserts new ones efficiently
- **Data Tracking**: Tracks when restaurants were first seen and their manual review status

### Data Storage Options
- **Primary Storage**: BigQuery tables for scalable, queryable storage
- **Optional Backups**: Export to Google Cloud Storage (GCS) in JSON format
- **Dual Table Support**: Separate tables for master data and detailed analysis

### FHRSID Lookup
- Query specific restaurants by their FHRSID
- Batch lookup of multiple FHRSIDs
- Update manual review status for selected restaurants

## Installation

1.  Clone this repository or download the source code.
2.  Ensure you have Python installed (version 3.7+ recommended).
3.  Install the necessary dependencies using pip:
    ```bash
    pip install -r requirements.txt
    ```

## Running the Application

Once the dependencies are installed, you can run the Streamlit application using the following command:

```bash
streamlit run st_app.py
```

This will typically open the application in your default web browser.

## Migration from JSON to BigQuery

If you have existing FSA master data in JSON format (either in GCS or local file), you can migrate it to BigQuery using the provided migration script:

### Migration Script Usage

```bash
# For GCS source
python migrate_json_to_bigquery.py \
    --json-source gs://bucket/fsa_master.json \
    --bq-destination project.dataset.table

# For local file source
python migrate_json_to_bigquery.py \
    --json-source /path/to/fsa_master.json \
    --bq-destination project.dataset.table

# Dry run to preview without writing
python migrate_json_to_bigquery.py \
    --json-source gs://bucket/fsa_master.json \
    --bq-destination project.dataset.table \
    --dry-run
```

The migration script will:
- Load your existing JSON data
- Convert it to the appropriate format for BigQuery
- Create the BigQuery table if it doesn't exist
- Upsert all records (update existing, insert new based on FHRSID)

## Usage Guide

### Fetch API Data Mode

1. **Enter Coordinates**: Input longitude,latitude pairs (one per line)
2. **Configure Settings**:
   - Max Results: Number of results per API call (1-5000)
   - GCS Destination: Optional folder for storing API scan results
   - Master BigQuery Table: The main table for storing all restaurant data (format: `project.dataset.table`)
   - GCS Backup: Optional JSON backup of master data to GCS
   - Detailed Table: Optional separate table for detailed analysis (can be same as master)
3. **Click "Fetch Data"**: The app will:
   - Fetch data from the FSA API for each coordinate pair
   - Load existing master data from BigQuery
   - Add new restaurants (deduplicated by FHRSID)
   - Update the master table in BigQuery
   - Optionally save backups to GCS

### FHRSID Lookup Mode

1. **Enter FHRSIDs**: Comma-separated list of restaurant IDs
2. **Enter BigQuery Table**: Table to query (format: `project.dataset.table`)
3. **Click "Lookup FHRSIDs"**: View restaurant details
4. **Update Manual Review**: Select restaurants and update their review status

## BigQuery Table Schema

The master restaurant table uses the following schema:

- `fhrsid` (STRING): Unique identifier for each restaurant
- `businessname` (STRING): Name of the business
- `addressline1`, `addressline2`, `addressline3` (STRING): Address fields
- `postcode` (STRING): Postal code
- `ratingvalue` (STRING): FSA rating value
- `ratingkey` (STRING): FSA rating key
- `ratingdate` (STRING): Date of rating
- `localauthorityname` (STRING): Local authority name
- `scores_hygiene` (INTEGER): Hygiene score
- `scores_structural` (STRING): Structural score
- `scores_confidenceinmanagement` (STRING): Management confidence score
- `schemetype` (STRING): Type of rating scheme
- `newratingpending` (BOOLEAN): Whether a new rating is pending
- `geocode_longitude` (FLOAT): Longitude coordinate
- `geocode_latitude` (FLOAT): Latitude coordinate
- `first_seen` (DATE): Date when restaurant was first added to master list
- `manual_review` (STRING): Manual review status
- `gemini_insights` (STRING): Optional AI-generated insights
