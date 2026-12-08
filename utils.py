import collections
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Dict, List
import unicodedata
from urllib.parse import urlencode

import requests
from skrutable.transliteration import Transliterator

T = Transliterator(from_scheme='IAST', to_scheme='HK')


def find_app_version():
    app_version_filepath = './VERSION'
    with open(app_version_filepath, 'r', encoding='utf8') as file:
        # Assuming the __version__ line is the first line
        return file.readline().strip().split('=')[1].strip().replace("'", "").replace('"', '')


def find_data_version():
    data_version_filepath = './static/data/VERSION'
    with open(data_version_filepath, 'r', encoding='utf8') as file:
        for line in file:
            if line.startswith('__data_version__'):
                return line.split('=')[1].strip().replace("'", "").replace('"', '')


def find_bundle_version():
    data_version_filepath = './static/data/VERSION'
    with open(data_version_filepath, 'r', encoding='utf8') as file:
        for line in file:
            if line.startswith('__bundle_version__'):
                return line.split('=')[1].strip().replace("'", "").replace('"', '')


# JSON log file for downloads
DOWNLOAD_LOG_FILE = "downloads.json"
if not os.path.exists(DOWNLOAD_LOG_FILE):
    with open(DOWNLOAD_LOG_FILE, 'w') as f:
        json.dump([], f)


def get_geolocation(ip_address):
    try:
        response = requests.get(f"https://ipinfo.io/{ip_address}/json")
        if response.status_code == 200:
            data = response.json()
            country = data.get("country", "Unknown")
            region = data.get("region", "Unknown")
            city = data.get("city", "Unknown")
        else:
            country, region, city = "Unknown", "Unknown", "Unknown"
    except Exception as e:
        logging.error(f"Geolocation error for IP {ip_address}: {e}")
        country, region, city = "Unknown", "Unknown", "Unknown"
    return country, region, city


def log_download(filename, ip, country, region, city, file_size, processing_time):
    log_entry = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "filename": filename,
        "ip_address": ip,
        "country": country,
        "region": region,
        "city": city,
        "file_size": file_size,
        "processing_time": processing_time
    }
    try:
        with open(DOWNLOAD_LOG_FILE, 'r+') as f:
            data = json.load(f)
            data.append(log_entry)
            f.seek(0)
            json.dump(data, f, indent=4)
    except Exception as e:
        logging.error(f"Error logging download: {e}")


def load_metadata(metadata_path=Path("static/data/metadata")) -> Dict:
    metadata_file = metadata_path / 'metadata.json'
    with open(metadata_file, encoding="utf-8") as f:
        metadata = json.load(f)
    ordered_metadata = collections.OrderedDict(sorted(metadata.items()))
    return ordered_metadata


def get_hidden_texts(raw_metadata: Dict) -> frozenset:
    """Filename stems of texts marked Hidden in the data repo (not yet public)."""
    return frozenset(raw_metadata.get('hidden', []))


def is_hidden(path, hidden_texts) -> bool:
    return Path(path).stem in hidden_texts


def get_filename_info(record):
    if 'Filename' not in record:
        raise(f"Filename missing for {record}")
    filename_base = record['Filename']
    original_submission_filename_extension = record.get('Original Submission Filetype')
    return filename_base, original_submission_filename_extension


def get_author_info(record):
    if 'Author' in record:
        return record['Author']
    if 'Authors' in record:
        return ', '.join(record['Authors'])
    if 'Attributed Author' in record:
        return record['Attributed Author']
    return ''


def get_pandit_ids(record, kind):
    """
    Comma-joined Pandit IDs of one kind ('Work', 'Author' or
    'Attributed Author'). hansel-data names the heading singular for one ID and
    plural for several ("Pandit Author ID" / "Pandit Author IDs"), so read either.
    """
    for key in (f'Pandit {kind} ID', f'Pandit {kind} IDs'):
        if key in record:
            ids = record[key]
            if isinstance(ids, list):
                return ','.join(ids)
            return str(ids)
    return ''


def get_pandit_author_info(record):
    return get_pandit_ids(record, 'Author') or get_pandit_ids(record, 'Attributed Author')

def get_panditya_url(record):
    pandit_author = get_pandit_author_info(record)
    pandit_work = get_pandit_ids(record, 'Work')
    if not(pandit_author or pandit_work):
        return ''

    params = {'hops': '1'}
    if pandit_author:
        params['authors'] = pandit_author
    if pandit_work:
        params['works'] = pandit_work
    return 'https://panditya.info/view?' + urlencode(params)


def get_edition_url(record):
    """
    URL for the "Edition (Printed)" link next to 'Edition Short'.

    By convention, the FIRST entry of 'Edition PDFs' is the PDF of the
    edition that 'Edition Short' names; later entries are other editions
    (older prints, the basis of a re-edition, etc.). So only the first
    entry is looked at, and only if the entry itself is a link, i.e.
    "[text](url)" at its start. An entry like "No PDF of the [... volume]
    (...) can be shared" gives no link, so the "Edition (Printed)" item
    is left off the page rather than pointing at a publisher's page or at
    a different book.
    """
    entries = record.get('Edition PDFs') or []
    if not entries:
        return ''
    match = re.match(r'\[[^\]]*\]\(([^)\s]+)\)', entries[0])
    return match.group(1) if match else ''


def get_other_contributors(record):
    return [name for name in record.get('Contributors', []) if name != 'Tyler Neill']


def process_metadata(raw_metadata: Dict[str, Dict]) -> List[Dict]:
    """
    :param raw_metadata: mapping with unique id (mostly = catalog num) to full record (~18 fields)
    :return: flattened list of dicts with error-checked values
    """
    metadata_subset = []
    for (key, record) in raw_metadata.items():
        if key in ("version", "hidden"):
            continue
        filename_base, original_submission_filename_extension = get_filename_info(record)
        panditya_url = get_panditya_url(record)
        edition_url = get_edition_url(record)
        metadata_subset.append({
            'Filename Base': filename_base,
            'Original Submission Filename Extension': original_submission_filename_extension,
            'Title': record['Title'],
            'Author': get_author_info(record),
            'Panditya URL': panditya_url,
            'Edition': record['Edition Short'],
            'Edition URL': edition_url,
            'Size (kb)': record['File Size (KB)'],
            'Genre': ', '.join(record['Genres']),
            'Additional Files': record.get('Additional Files', []),
            'Other Contributors': get_other_contributors(record)
        })
    sorted_metadata_subset = sorted(metadata_subset, key=lambda x: custom_sort_key(x['Title']))
    return sorted_metadata_subset


sanskrit_alphabet = [
    'a', 'ā', 'i', 'ī', 'u', 'ū', 'ṛ', 'ṝ', 'ḷ', 'ḹ', 'e', 'ai', 'o', 'au',
    'k', 'kh', 'g', 'gh', 'ṅ',
    'c', 'ch', 'j', 'jh', 'ñ',
    'ṭ', 'ṭh', 'ḍ', 'ḍh', 'ṇ',
    't', 'th', 'd', 'dh', 'n',
    'p', 'ph', 'b', 'bh', 'm',
    'y', 'r', 'l', 'v',
    'ś', 'ṣ', 's',
    'h',
    'ṃ', 'ḥ'
]


# Create a mapping of each symbol to its position
custom_order = {char: idx for idx, char in enumerate(sanskrit_alphabet)}


# Custom sort function
def custom_sort_key(word):
    word = word.lower()  # Normalize case to lowercase
    return [custom_order.get(word[i:i+2], custom_order.get(word[i], len(sanskrit_alphabet)))
            for i in range(len(word))]


def get_normalized_filename(filename, form='NFD'):
    return unicodedata.normalize(form, filename)



def calculate_all_sizes(file_type_paths: Dict[str, Path], data_path: Path, hidden_texts=frozenset()):
    """
    Calculates all file group sizes and the total collection size.
    """
    logging.info("Calculating all file and group sizes...")

    file_group_sizes_mb = {}

    def is_counted(p):
        return p.is_file() and p.suffix != '.zip' and not is_hidden(p, hidden_texts)

    def get_rounded_mb_size(bytes_value):
        """
        Round to either 1 decimal place or 2.
        """
        mb_value = bytes_value / 1024 / 1024
        if round(mb_value, 1) == 0 and bytes_value > 0:
            return round(mb_value, 2)
        else:
            return round(mb_value, 1)
    
    # Calculate individual group sizes
    for key, path in file_type_paths.items():
        total_group_bytes = 0
        if path.exists():
            if path.is_file():
                total_group_bytes = path.stat().st_size
            elif path.is_dir():
                total_group_bytes = sum(p.stat().st_size for p in path.rglob('*') if is_counted(p))
        file_group_sizes_mb[key] = get_rounded_mb_size(total_group_bytes)
    logging.info(f"File group sizes (MB): {file_group_sizes_mb}")

    # Calculate total size from 'texts' and 'metadata' folders
    texts_path = data_path / 'texts'
    metadata_path = data_path / 'metadata'
    
    total_corpus_bytes = 0
    rich_html_path = texts_path / 'transforms' / 'html' / 'rich'
    if texts_path.is_dir():
        total_corpus_bytes += sum(p.stat().st_size for p in texts_path.rglob('*') if is_counted(p) and not str(p).startswith(str(rich_html_path)))
    if metadata_path.is_dir():
        total_corpus_bytes += sum(p.stat().st_size for p in metadata_path.rglob('*') if is_counted(p))

    total_corpus_size_mb = get_rounded_mb_size(total_corpus_bytes)
    logging.info(f"Total size calculated: {total_corpus_size_mb} MB")

    # Calculate plain text size
    plain_text_path = file_type_paths['txt']
    plain_text_bytes = 0
    if plain_text_path.is_dir():
        plain_text_bytes = sum(p.stat().st_size for p in plain_text_path.rglob('*') if is_counted(p))
    plain_text_size_mb = get_rounded_mb_size(plain_text_bytes)
    logging.info(f"Plain text size calculated: {plain_text_size_mb} MB")

    return file_group_sizes_mb, total_corpus_size_mb, plain_text_size_mb
