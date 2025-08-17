import csv
import os
from datetime import datetime

def get_current_date() -> str:
    """
    Get the current date in 'YYYY-MM-DD' format.
    """
    return datetime.now().strftime('%Y-%m-%d')

def get_current_time() -> str:
    """
    Get the current time in 'HH:MM:SS' format.
    """
    return datetime.now().strftime('%H:%M:%S')

def append_to_csv(file_path: str, data: list):
    """
    Append data to the specified CSV file.
    If the file does not exist, create a new one.

    Args:
        file_path (str): Path to the CSV file
        data (list): Data to append (as a list)
    """
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, mode='a', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow(data)

def read_csv(file_path: str) -> list:
    """
    Read the specified CSV file and return its data as a list.

    Args:
        file_path (str): Path to the CSV file

    Returns:
        list: Contents of the CSV file (as a list)
    """
    if not os.path.exists(file_path):
        return []
    with open(file_path, mode='r', newline='', encoding='utf-8') as file:
        reader = csv.reader(file)
        return list(reader)

def log_message(message: str):
    """
    Output a log message to the console.

    Args:
        message (str): Message to output
    """
    print(f"[{get_current_time()}] {message}")
