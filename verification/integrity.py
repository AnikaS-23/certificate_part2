import hashlib
from pathlib import Path


def calculate_pdf_hash(pdf_path):
    """Calculate SHA-256 hash of a PDF file."""

    file_path = Path(pdf_path)

    if not file_path.exists():
        raise FileNotFoundError("Certificate PDF not found")

    sha256 = hashlib.sha256()

    with open(file_path, "rb") as pdf_file:
        for chunk in iter(lambda: pdf_file.read(4096), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def verify_pdf_integrity(pdf_path, stored_hash):
    """Compare the current PDF hash with the stored hash."""

    if not stored_hash:
        return False

    try:
        current_hash = calculate_pdf_hash(pdf_path)
        return current_hash == stored_hash

    except FileNotFoundError:
        return False
