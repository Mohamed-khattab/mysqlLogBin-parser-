#!/usr/bin/env python3
"""
MySQL Binary Log Parser
Extracts original data from UPDATE statements and creates batch INSERT queries
"""

import re
from datetime import datetime
from typing import List, Dict, Optional

# Column mapping from the table signature
COLUMNS = ['id', 'invoice_id', 'recipe_id', 'quantity', 'price', 'expire_date', 
           'total_price', 'status', 'created_at', 'updated_at']

BATCH_SIZE = 1000


def parse_value(line: str) -> tuple:
    """Parse a single @N value line from the binlog"""
    # Extract @N and the value
    match = re.match(r'###\s+@(\d+)=(.*)', line)
    if not match:
        return None, None
    
    field_num = int(match.group(1))
    value_str = match.group(2).strip()
    
    # Handle NULL
    if 'is_null=1' in value_str:
        return field_num, 'NULL'
    
    # Extract string values (quoted)
    string_match = re.match(r"'([^']*)'", value_str)
    if string_match:
        return field_num, string_match.group(1)
    
    # Extract numeric values (before any comment)
    numeric_match = re.match(r'([0-9.]+)', value_str)
    if numeric_match:
        value = numeric_match.group(1)
        
        # Check if it's a TIMESTAMP
        if 'TIMESTAMP' in value_str:
            # Convert Unix timestamp to MySQL datetime format
            try:
                ts = int(float(value))
                dt = datetime.fromtimestamp(ts)
                return field_num, dt.strftime('%Y-%m-%d %H:%M:%S')
            except:
                return field_num, value
        
        # Check if it's an ENUM (status field)
        if 'ENUM' in value_str:
            # 1 = active, 2 = inactive (based on table definition)
            enum_val = int(float(value))
            return field_num, 'active' if enum_val == 1 else 'inactive'
        
        return field_num, value
    
    return field_num, None


def extract_where_values(lines: List[str]) -> Optional[Dict[int, str]]:
    """Extract values from a WHERE clause"""
    values = {}
    
    for line in lines:
        field_num, value = parse_value(line)
        if field_num is not None:
            values[field_num] = value
    
    return values if values else None


def format_sql_value(value: str) -> str:
    """Format a value for SQL INSERT"""
    if value == 'NULL':
        return 'NULL'
    
    # Check if it's a number (not a string that looks like a date or ID)
    try:
        # Try to parse as float
        float_val = float(value)
        # If it has a decimal point or scientific notation, keep as is
        if '.' in value or 'e' in value.lower():
            return str(value)
        # Otherwise, it's an integer
        return str(int(float_val))
    except ValueError:
        # It's a string, quote it and escape single quotes
        escaped = value.replace("'", "''")
        return f"'{escaped}'"


def values_to_row(values: Dict[int, str]) -> Optional[str]:
    """Convert a values dict to a SQL VALUES row, skipping @3"""
    try:
        # Map @fields to actual columns (skipping @3 which seems to be extra)
        # @1=id, @2=invoice_id, @3=SKIP, @4=recipe_id, @5=quantity, @6=price,
        # @7=expire_date, @8=total_price, @9=status, @10=created_at, @11=updated_at
        
        field_mapping = {
            1: 0,   # @1 -> id
            2: 1,   # @2 -> invoice_id
            4: 2,   # @4 -> recipe_id (skip @3)
            5: 3,   # @5 -> quantity
            6: 4,   # @6 -> price
            7: 5,   # @7 -> expire_date
            8: 6,   # @8 -> total_price
            9: 7,   # @9 -> status
            10: 8,  # @10 -> created_at
            11: 9,  # @11 -> updated_at
        }
        
        row_values = [None] * len(COLUMNS)
        
        for field_num, col_idx in field_mapping.items():
            if field_num in values:
                row_values[col_idx] = format_sql_value(values[field_num])
        
        # Check if we have all required values
        if all(v is not None for v in row_values):
            return '(' + ', '.join(row_values) + ')'
        
        return None
    except Exception as e:
        print(f"Error converting values to row: {e}")
        return None


def parse_binlog(input_file: str, output_file: str, table_signature_file: str):
    """Main parser function"""
    
    print(f"Reading table signature from {table_signature_file}...")
    with open(table_signature_file, 'r') as f:
        create_table = f.read().strip()
    
    print(f"Parsing binary log from {input_file}...")
    print(f"Output will be written to {output_file}")
    
    records = []
    current_where_lines = []
    in_where_clause = False
    total_updates = 0
    
    with open(input_file, 'r') as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            
            # Detect UPDATE statement
            if line.startswith('### UPDATE') and 'invoice_recipe' in line:
                total_updates += 1
                if total_updates % 10000 == 0:
                    print(f"Processed {total_updates} UPDATE statements, extracted {len(records)} records...")
            
            # Detect WHERE clause start
            elif line == '### WHERE':
                in_where_clause = True
                current_where_lines = []
            
            # Detect SET clause (end of WHERE)
            elif line == '### SET':
                if in_where_clause and current_where_lines:
                    values = extract_where_values(current_where_lines)
                    if values:
                        row = values_to_row(values)
                        if row:
                            records.append(row)
                
                in_where_clause = False
                current_where_lines = []
            
            # Collect WHERE clause lines
            elif in_where_clause and line.startswith('###   @'):
                current_where_lines.append(line)
    
    print(f"\nTotal UPDATE statements found: {total_updates}")
    print(f"Total records extracted: {len(records)}")
    
    # Write output SQL file
    print(f"\nWriting output to {output_file}...")
    
    with open(output_file, 'w') as f:
        # Write CREATE TABLE
        f.write("-- Reconstructed invoice_recipe table\n")
        f.write("-- Generated from MySQL binary log\n\n")
        f.write("DROP TABLE IF EXISTS `invoice_recipe`;\n\n")
        f.write(create_table)
        f.write(";\n\n")
        
        # Write batch INSERT statements
        total_batches = (len(records) + BATCH_SIZE - 1) // BATCH_SIZE
        
        for batch_num in range(total_batches):
            start_idx = batch_num * BATCH_SIZE
            end_idx = min(start_idx + BATCH_SIZE, len(records))
            batch_records = records[start_idx:end_idx]
            
            f.write(f"-- Batch {batch_num + 1} of {total_batches} ({len(batch_records)} records)\n")
            f.write(f"INSERT INTO `invoice_recipe` ({', '.join([f'`{col}`' for col in COLUMNS])}) VALUES\n")
            
            for i, record in enumerate(batch_records):
                if i < len(batch_records) - 1:
                    f.write(f"{record},\n")
                else:
                    f.write(f"{record};\n")
            
            f.write("\n")
            
            if (batch_num + 1) % 10 == 0:
                print(f"Written {batch_num + 1}/{total_batches} batches...")
    
    print(f"\n✓ Successfully created {output_file}")
    print(f"  - Total records: {len(records)}")
    print(f"  - Total batches: {total_batches}")
    print(f"  - Records per batch: {BATCH_SIZE}")


if __name__ == '__main__':
    import sys
    
    input_file = 'undo02.sql'
    output_file = 'invoice_recipe_restored.sql'
    table_signature_file = 'table_signature.md'
    
    # Allow command line arguments
    if len(sys.argv) > 1:
        input_file = sys.argv[1]
    if len(sys.argv) > 2:
        output_file = sys.argv[2]
    if len(sys.argv) > 3:
        table_signature_file = sys.argv[3]
    
    try:
        parse_binlog(input_file, output_file, table_signature_file)
    except FileNotFoundError as e:
        print(f"Error: File not found - {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

