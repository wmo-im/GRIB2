

# This script checks changed GRIB2_CodeFlag_.*_CodeTable_en.csv files.
# It validates CodeFlag values against the final Missing value and local-use ranges.

import re
import sys
import csv
import subprocess


def get_changed_files():
    """Get list of changed files."""
    result = subprocess.run(
        ['git', 'diff', '--name-only', 'origin/master..HEAD'],
        capture_output=True,
        text=True,
        check=True
    )
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def get_changed_lines(changed_file):
    """Get changed line numbers by tracking modified rows in new file."""
    changed_file = changed_file.strip().replace('\\', '/')
    result = subprocess.run(
        ['git', 'diff', '--unified=0', 'origin/master..HEAD', '--', changed_file],
        capture_output=True,
        text=True,
        check=True
    )

    changed_lines = set()
    current_line = None
    
    for line in result.stdout.splitlines():
        # Parse hunk headers (new-file side)
        hunk_match = re.match(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', line)
        if hunk_match:
            current_line = int(hunk_match.group(1))
            continue

        if current_line is None:
            continue

        if line.startswith('+') and not line.startswith('+++'):
            if re.search(r',\d{6}[,]', line):
                changed_lines.add(current_line)
            current_line += 1
        elif line.startswith(' ') and not line.startswith('@@'):
            current_line += 1

    return changed_lines

def split_subtables(rows):
    """Split rows into consecutive groups sharing Title_en/SubTitle_en.

    Returns a list of (first_line_number, subtitle, rows). Some files (e.g. 4.1)
    contain several independent tables distinguished by SubTitle_en.
    """
    groups = []
    previous_key = None
    for line_number, row in enumerate(rows, start=2):
        key = (row.get('Title_en', '').strip(), row.get('SubTitle_en', '').strip())
        if key != previous_key:
            groups.append((line_number, key[1], []))
            previous_key = key
        groups[-1][2].append(row)
    return groups


def validate_codeflag(file_path, table_name):
    errors = []
    warnings = []
    with open(file_path, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))

    if not rows:
        warnings.append(f"{table_name}: Table is empty; validation skipped")
        return errors, warnings

    groups = split_subtables(rows)
    for first_line, subtitle, group_rows in groups:
        name = f"{table_name} [{subtitle}]" if len(groups) > 1 and subtitle else table_name
        group_errors, group_warnings = validate_subtable(group_rows, first_line, name)
        errors.extend(group_errors)
        warnings.extend(group_warnings)
    return errors, warnings


def validate_subtable(rows, first_line, table_name):
    errors = []
    warnings = []

    last_line = first_line + len(rows) - 1
    meaning = rows[-1].get('MeaningParameterDescription_en', '').strip()
    if meaning != 'Missing':
        warnings.append(
            f"{table_name} Line {last_line}: Last row is not marked 'Missing'; validation skipped"
        )
        return errors, warnings

    missing_codeflag = rows[-1].get('CodeFlag', '').strip()
    if not re.fullmatch(r'\d+', missing_codeflag):
        errors.append(
            f"{table_name} Line {last_line}: Missing CodeFlag must be a numeric value, found '{missing_codeflag}'"
        )
        return errors, warnings
    missing_value = int(missing_codeflag)

    local_use_ranges = []
    for line_number, row in enumerate(rows[:-1], start=first_line):
        codeflag = row.get('CodeFlag', '').strip()
        meaning = row.get('MeaningParameterDescription_en', '').strip()
        if meaning == 'Reserved for local use' and re.fullmatch(r'\d+-\d+', codeflag):
            start, end = map(int, codeflag.split('-'))
            local_use_ranges.append((line_number, start, end))

    for line_number, row in enumerate(rows[:-1], start=first_line):
        codeflag = row.get('CodeFlag', '').strip()
        if re.fullmatch(r'\d+', codeflag):
            start = end = int(codeflag)
        elif re.fullmatch(r'\d+-\d+', codeflag):
            start, end = map(int, codeflag.split('-'))
        else:
            errors.append(f"{table_name} Line {line_number}: Invalid CodeFlag '{codeflag}'; expected a numeric value or range")
            continue

        if start > end:
            errors.append(f"{table_name} Line {line_number}: Invalid CodeFlag range '{codeflag}'; start must not exceed end")
            continue

        if max(start, end) >= missing_value:
            errors.append(f"{table_name} Line {line_number}: CodeFlag '{codeflag}' must be less than Missing value '{missing_value}'")
        for reserved_line, reserved_start, reserved_end in local_use_ranges:
            if line_number != reserved_line and start <= reserved_end and end >= reserved_start:
                errors.append(f"{table_name} Line {line_number}: CodeFlag '{codeflag}' overlaps range '{reserved_start}-{reserved_end}' marked 'Reserved for local use'")
    return errors, warnings

# Get changed files
changed_files = get_changed_files()
codeTablefiles = [
    f for f in changed_files
    if f.replace('\\', '/').split('/')[-1].startswith('GRIB2_CodeFlag_')
    and f.replace('\\', '/').split('/')[-1].endswith('_CodeTable_en.csv')
]

errors = []
warnings = []
for file in sorted(codeTablefiles):
    match = re.search(r'GRIB2_CodeFlag_(.*?)_CodeTable_en\.csv$', file)
    version_str = f" ({match.group(1)})" if match else ""
    file_errors, file_warnings = validate_codeflag(file, f'GRIB2_CodeFlag{version_str}')
    errors.extend(file_errors)
    warnings.extend(file_warnings)

for warning in warnings:
    print(f"Warning: {warning}")
if errors:
    for err in errors:
        print(err)
    sys.exit(1)
else:
    sys.exit(0)
