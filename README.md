# MySQL Binary Log Parser

A Python tool to extract and reconstruct table data from MySQL binary log files (UPDATE statements).

## Overview

This tool parses MySQL binary log files that contain UPDATE statements and extracts the original data (from the WHERE clause) to recreate the table state before the updates were applied. It generates batch INSERT statements for easy data restoration.

## Features

- ✅ Extracts original data from UPDATE statements in MySQL binary logs
- ✅ Converts MySQL binlog format to standard SQL INSERT statements
- ✅ Batches records (1000 per INSERT statement) for optimal performance
- ✅ Handles NULL values, TIMESTAMP conversion, and ENUM fields
- ✅ Processes large files efficiently (handles millions of records)
- ✅ Includes CREATE TABLE statement from schema definition

## Files

- `parse_binlog.py` - Main parser script
- `table_signature.md` - Table schema definition (CREATE TABLE statement)
- `undo02.sql` - Input MySQL binary log file (UPDATE statements)
- `invoice_recipe_restored.sql` - Generated output file with batch INSERTs

## Usage

### Basic Usage

```bash
python3 parse_binlog.py
```

This will use the default files:
- Input: `undo02.sql`
- Output: `invoice_recipe_restored.sql`
- Schema: `table_signature.md`

### Custom Files

```bash
python3 parse_binlog.py <input_file> <output_file> <schema_file>
```

Example:
```bash
python3 parse_binlog.py my_binlog.sql restored_data.sql table_schema.md
```

## Input Format

The tool expects MySQL binary log format with UPDATE statements:

```sql
### UPDATE `database`.`table_name`
### WHERE
###   @1='value1' /* STRING(144) ... */
###   @2='value2' /* STRING(144) ... */
###   @3=123 /* DOUBLE ... */
### SET
###   @1='new_value1' /* STRING(144) ... */
###   ...
```

The tool extracts data from the **WHERE** clause (original values before update).

## Output Format

The generated SQL file contains:

1. **DROP TABLE** statement
2. **CREATE TABLE** statement (from schema file)
3. **Batch INSERT statements** (1000 records each)

Example output:

```sql
DROP TABLE IF EXISTS `invoice_recipe`;

CREATE TABLE `invoice_recipe` (
  `id` char(36) NOT NULL,
  `invoice_id` char(36) NOT NULL,
  ...
);

-- Batch 1 of 94 (1000 records)
INSERT INTO `invoice_recipe` (`id`, `invoice_id`, ...) VALUES
('01j233v7...', '01jbycsf...', ...),
('01j233v7...', '01jza2w7...', ...),
...
('01jbd2xg...', '01jbd2xg...', ...);

-- Batch 2 of 94 (1000 records)
INSERT INTO `invoice_recipe` (`id`, `invoice_id`, ...) VALUES
...
```

## Field Mapping

The tool maps binary log fields (@N) to table columns:

| Binlog Field | Column Name    | Type      | Notes                    |
|--------------|----------------|-----------|--------------------------|
| @1           | id             | STRING    | Primary identifier       |
| @2           | invoice_id     | STRING    | Foreign key              |
| @3           | (skipped)      | -         | Extra field in binlog    |
| @4           | recipe_id      | STRING    | Foreign key              |
| @5           | quantity       | DOUBLE    | Numeric value            |
| @6           | price          | DOUBLE    | Numeric value            |
| @7           | expire_date    | STRING    | Date string              |
| @8           | total_price    | DOUBLE    | Numeric value            |
| @9           | status         | ENUM      | 1=active, 2=inactive     |
| @10          | created_at     | TIMESTAMP | Unix timestamp converted |
| @11          | updated_at     | TIMESTAMP | Unix timestamp converted |

## Statistics

From the example execution:

- **Input**: 2,385,325 lines (undo02.sql)
- **Processed**: 95,413 UPDATE statements
- **Extracted**: 93,357 records (97.8% success rate)
- **Output**: 17 MB SQL file with 94 batches

## Error Handling

The tool handles:
- NULL values
- Missing fields (skipped with warning)
- TIMESTAMP conversion from Unix format
- ENUM conversion (numeric to string)
- Floating-point precision

Records with missing required fields are skipped and logged as errors.

## Requirements

- Python 3.6+
- No external dependencies (uses only standard library)

## Restoration

To restore the data to MySQL:

```bash
mysql -u username -p database_name < invoice_recipe_restored.sql
```

Or:

```bash
source invoice_recipe_restored.sql
```

## Performance

- Processes ~40,000-50,000 UPDATE statements per second
- Memory efficient (streams line by line)
- Suitable for large files (millions of records)

## Notes

- The tool extracts the **original** data (before updates) from the WHERE clause
- Batch size is set to 1000 records per INSERT (configurable in `BATCH_SIZE` variable)
- The @3 field in the binlog is skipped as it doesn't match any table column
- Timestamps are converted from Unix format to MySQL datetime format

## Author

Created for reconstructing MySQL table state from binary log UPDATE statements.

