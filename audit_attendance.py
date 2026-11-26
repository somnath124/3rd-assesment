
import csv
import re
import time
from datetime import datetime, timedelta
from functools import wraps


class InvalidHeaderError(Exception):
    pass


class InvalidTimestampError(Exception):
    pass


EXPECTED_HEADERS: list = [
    'employee_id',
    'employee_name',
    'device_ip',
    'punch_type',
    'punch_time',
    'building_code'
]


def execution_time(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()

        result = func(*args, **kwargs)

        end_time = time.time()

        print("Execution time:", end_time - start_time, "seconds")

        return result

    return wrapper


def read_csv(file_name: str) -> list:
    with open(file_name, 'r', encoding='utf-8') as file:
        reader = csv.DictReader(file)

        if reader.fieldnames != EXPECTED_HEADERS:
            raise InvalidHeaderError("Invalid CSV header")

        rows: list = list(reader)

    return rows


def validate_employee_id(employee_id: str) -> bool:
    if re.fullmatch(r'E[0-9]{3}', employee_id):
        return True
    else:
        return False


def validate_device_ip(device_ip: str) -> bool:
    if re.fullmatch(r'([0-9]{1,3}\.){3}[0-9]{1,3}', device_ip):
        parts = device_ip.split('.')

        for part in parts:
            if int(part) > 255:
                return False

        return True
    else:
        return False


def validate_punch_type(punch_type: str) -> bool:
    if punch_type in ['IN', 'OUT']:
        return True
    else:
        return False


def validate_timestamp(punch_time: str) -> datetime:
    try:
        return datetime.strptime(punch_time, '%d-%m-%Y %H:%M:%S')
    except ValueError:
        raise InvalidTimestampError("Invalid timestamp")


def get_working_date(punch_type: str, punch_time: datetime):
    if punch_type == 'OUT' and punch_time.hour < 4:
        return (punch_time - timedelta(days=1)).date()
    else:
        return punch_time.date()


def write_csv(file_name: str, records: list, headers: list) -> None:
    with open(file_name, 'w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=headers,extrasaction='ignore')
        writer.writeheader()
        writer.writerows(records)


def generate_summary(file_name: str, **kwargs) -> None:
    with open(file_name, 'w', encoding='utf-8') as file:
        for key, value in kwargs.items():
            file.write(f'{key}: {value}\n')


@execution_time
def audit_attendance(rows: list):

    clean_rows: list = []
    duplicate_rows: list = []
    suspicious_rows: list = []
    rejected_rows: list = []

    seen_punches: dict = {}
    employee_buildings: dict = {}

    valid_rows: list = []

    for row in rows:

        if not validate_employee_id(row['employee_id']):
            rejected_row = row.copy()
            rejected_row['reason'] = 'Invalid employee ID'
            rejected_rows.append(rejected_row)
            continue

        if not validate_device_ip(row['device_ip']):
            rejected_row = row.copy()
            rejected_row['reason'] = 'Invalid device IP'
            rejected_rows.append(rejected_row)
            continue

        if not validate_punch_type(row['punch_type']):
            rejected_row = row.copy()
            rejected_row['reason'] = 'Invalid punch type'
            rejected_rows.append(rejected_row)
            continue

        try:
            punch_time = validate_timestamp(row['punch_time'])

            working_date = get_working_date(
                row['punch_type'], punch_time
            )

            valid_row = row.copy()
            valid_row['working_date'] = str(working_date)
            valid_row['punch_datetime'] = punch_time

            valid_rows.append(valid_row)

        except InvalidTimestampError as e:
            rejected_row = row.copy()
            rejected_row['reason'] = str(e)
            rejected_rows.append(rejected_row)

    valid_rows.sort(key=lambda x: x['punch_datetime'])

    for row in valid_rows:

        employee_id = row['employee_id']
        punch_type = row['punch_type']
        device_ip = row['device_ip']
        punch_time = row['punch_datetime']
        building_code = row['building_code']
        working_date = row['working_date']

        duplicate_key = (employee_id, punch_type, device_ip)

        is_duplicate = False

        if duplicate_key in seen_punches:

            for previous_time in seen_punches[duplicate_key]:

                time_difference = abs(
                    (punch_time - previous_time).total_seconds()
                )

                if time_difference <= 60:
                    is_duplicate = True
                    break

        if duplicate_key not in seen_punches:
            seen_punches[duplicate_key] = []

        seen_punches[duplicate_key].append(punch_time)

        if is_duplicate:
            duplicate_row = row.copy()
            duplicate_row['reason'] = 'Duplicate punch within 60 seconds'
            duplicate_rows.append(duplicate_row)
            continue

        building_key = (employee_id, working_date)

        if building_key not in employee_buildings:
            employee_buildings[building_key] = set()

        employee_buildings[building_key].add(building_code)

        clean_rows.append(row.copy())

    suspicious_keys = set()

    for key, buildings in employee_buildings.items():

        if len(buildings) > 1:
            suspicious_keys.add(key)

    final_clean_rows: list = []

    for row in clean_rows:

        building_key = (
            row['employee_id'],
            row['working_date']
        )

        if building_key in suspicious_keys:

            suspicious_row = row.copy()
            suspicious_row['reason'] = 'Employee punched in different buildings'
            suspicious_rows.append(suspicious_row)

        else:
            final_clean_rows.append(row.copy())

    return (
        final_clean_rows,
        duplicate_rows,
        suspicious_rows,
        rejected_rows
    )


if __name__ == '__main__':

    try:

        rows = read_csv('raw_punches.csv')

        clean_rows, duplicate_rows, suspicious_rows, rejected_rows = audit_attendance(rows)

        print('Total records:', len(rows))
        print('Clean records:', len(clean_rows))
        print('Duplicate records:', len(duplicate_rows))
        print('Suspicious records:', len(suspicious_rows))
        print('Rejected records:', len(rejected_rows))

        write_csv(
            'clean_punches.csv',
            clean_rows,
            EXPECTED_HEADERS + ['working_date']
        )

        write_csv(
            'rejected_punches.csv',
            rejected_rows,
            EXPECTED_HEADERS + ['reason']
        )

        employee_summary: dict = {}

        for row in clean_rows:

            employee_id = row['employee_id']

            if employee_id not in employee_summary:
                employee_summary[employee_id] = 0

            employee_summary[employee_id] += 1

        generate_summary(
            'audit_summary.txt',
            total_records=len(rows),
            clean_records=len(clean_rows),
            duplicate_records=len(duplicate_rows),
            suspicious_records=len(suspicious_rows),
            rejected_records=len(rejected_rows),
            employee_summary=employee_summary
        )

    except (InvalidHeaderError, FileNotFoundError, PermissionError) as e:
        print("Error:", e)
