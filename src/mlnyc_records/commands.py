"""MyLibraryNYC record builder commands."""

import datetime
import json
import logging
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from mlnyc_records.build import TeacherSetBuilder

logger = logging.getLogger(__name__)


def read_json_files(path: str | None = "data/json") -> list[(Path, dict[str, Any])]:
    """Create list of MLN json files and parse file data."""
    dir_path = Path(path)
    file_list = [i for i in dir_path.iterdir() if i.is_file()]
    files = []
    for file_path in file_list:
        with open(file_path, "rb") as fh:
            json_data = json.load(fh)
            taxonomies = defaultdict(list)
            for taxonomy in json_data["taxonomies"]:
                values = taxonomy["values"]
                if isinstance(values, list):
                    taxonomies[taxonomy["name"]].extend(values)
                else:
                    taxonomies[taxonomy["name"]].append(values)
            items = []
            special_formats = []
            for item in json_data["items"]:
                item_data = {
                    "copies": item["copies"],
                    "isbn": item["isbn"],
                    "format": item["format"],
                    "title": item["title"],
                }
                if item["format"] in ["puppets", "textile"]:
                    special_formats.append(item_data)
                else:
                    items.append(item_data)
            json_out = {
                "set_title": json_data["curation_list_name"],
                "copies_of_set": json_data["copies_to_procure"],
                "items": items,
                "local_genre_term": taxonomies.get("genre", []),
                "local_topic_term": taxonomies.get("topic", []),
                "grade_level": taxonomies["grade"][0],
                "subject": taxonomies["subject"][0],
                "set_type": taxonomies["set_type"][0],
                "language": taxonomies["language"][0],
            }
            files.append((file_path, json_out))
    return files


def create_outfile() -> str:
    """Create .mrc file where files will be written."""
    today_str = datetime.datetime.strftime(datetime.date.today(), "%y%m%d")
    n = 1
    while True:
        outfile = Path(f"data/marc/{today_str}_PROCESSED_{n:02}.mrc")
        if not outfile.exists():
            return outfile
        n += 1


def build_records(outfile: str | None = None) -> None:
    """Build records from MLN json files.

    This is the primary command for the MLN record builder CLI.
    It reads a list of files from the /data/json directory, parses json, creates
    records, validates new MARC records, and moves files to /data/processed
    directory if successful. Records that do not validate are left in the /data/json
    directory.
    """
    builder = TeacherSetBuilder()
    outfile = create_outfile()
    data = read_json_files()
    for file_path, set_json in data:
        control_number = builder.ctrl_number_gen.get_next_control_number()
        try:
            teacher_set = builder.build_teacher_set(**set_json)
        except ValidationError as e:
            logger.error(f"Validation errors for set: {e.json()}.")
        else:
            valid_set_copies = builder.build_set_copies(
                teacher_set, control_number=control_number
            )
            builder.write_marc_to_file(set_bibs=valid_set_copies, out_file=outfile)
            builder.ctrl_number_gen.save_state()
            destination_dir = Path("data/processed")
            shutil.move(file_path, destination_dir / file_path.name)
