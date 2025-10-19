# To-Do List: Refactoring the Intelligent Import Feature

This to-do list outlines the steps to refactor the `intelligent_import` application to align with the original plan of importing data into the existing MIS database tables, while retaining the excellent workflow and auditing features of the current implementation.

## Phase 1: Core Refactoring - From Schema Creation to Table Mapping

### 1. Adapt the Core Models

-   **Modify `SchemaTemplate` to `ReportTemplate`:**
    -   Rename the `SchemaTemplate` model to `ReportTemplate`.
    -   Remove the `schema_definition` field.
    -   Add a `target_table` field to specify the existing database table (e.g., `mis_app_sewingproduction`).
    -   Add a `column_mapping` JSON field to store the mapping from file columns to the `target_table` fields.

-   **Simplify `ImportSession`:**
    -   Remove the `proposed_schema` and `final_schema` fields.
    -   Keep the `column_mapping` field, which will now store the mapping for the specific session.
    -   The `status` choices should be updated to reflect the new workflow (e.g., remove `schema_defined`, `schema_approved`, `creating_schema`).

-   **Create `MasterDataCandidate` Model:**
    -   Implement the `MasterDataCandidate` model as planned to track new master data entries that need user approval before being added to the main database.

### 2. Refactor the Analysis Service (`SchemaAnalyzer`)

-   **Change the Goal from Schema Suggestion to Table Identification and Mapping:**
    -   Instead of suggesting a new schema, the analyzer should identify the most likely `target_table` from the existing database.
    -   It should then suggest a `column_mapping` from the file's columns to the fields of the identified `target_table`.
    -   The logic for matching templates (`ReportTemplate`) should be updated to find the best mapping for the identified table.

## Phase 2: Master Data Handling

### 1. Implement Name-to-Code Conversion

-   Create a `MasterDataService` that can:
    -   Take a list of names from a column in the uploaded file (e.g., a list of buyer names).
    -   Look up each name in the corresponding master data table (e.g., `mis_app_buyer`).
    -   Return the corresponding primary keys (IDs).

### 2. Implement Master Data Proposal Workflow

-   During the data validation step, if a name from the file is not found in the master data table, the `MasterDataService` should:
    -   Create a `MasterDataCandidate` record with the proposed new name.
    -   Flag this in the UI for the user to review.
-   Create a UI and backend logic for users to approve or reject these candidates.
-   When a candidate is approved, the `MasterDataService` should create the new record in the appropriate master data table and then use the new ID for the import.

## Phase 3: Update Data Processing and Import

### 1. Refactor the Data Validation Service (`data_processing.py`)

-   The `process_and_validate_data` function should be updated to:
    -   Use the `MasterDataService` to perform name-to-code conversion.
    -   Validate the data against the rules of the *existing* target table (e.g., data types, constraints).
    -   Perform duplicate checks against the data already in the target table.
    -   Validate hierarchical rules against the existing data.

### 2. Refactor the Data Import Service (`data_processing.py`)

-   The `execute_data_import` function should be updated to:
    -   Insert the validated and transformed data into the *existing* target table.
    -   It should use the foreign key IDs obtained from the name-to-code conversion.

## Phase 4: User Interface and Workflow

### 1. Redesign the UI

-   Replace the schema definition interface with a user-friendly column mapping interface where users can:
    -   See the columns from their file.
    -   For each column, choose a target field from the identified target table.
    -   See the suggested mappings from the analyzer.
-   Create a new UI for reviewing and approving `MasterDataCandidate`s.
-   The data preview should show how the data will look after name-to-code conversion.

### 2. Adapt the Workflow

-   Keep the existing multi-step workflow (upload, analyze, map, validate, approve, import), but adapt the steps:
    -   "Define Schema" becomes "Map Columns".
    -   "Approve Schema" becomes "Approve Mapping and Master Data".
    -   "Create Schema" is removed.
-   The `ImportSession` status choices should be updated to reflect this new workflow.

## Phase 5: Keep the Good Stuff

### 1. Retain Auditing and Logging

-   The `SchemaAuditLog` can be renamed to `ImportAuditLog` and be used to log all actions during the import process.
-   The `DataLineage` model should be kept as is, as it provides excellent traceability for the imported data.

### 2. Keep Rollback and System Configuration

-   The rollback functionality is a great feature and should be adapted to work with the new import logic.
-   The `SystemConfiguration` model should be kept for managing settings.

By following this to-do list, you can leverage the robust architecture you've already built and adapt it to meet the original requirements of the project.
