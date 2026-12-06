"""Inspect the KIT v2 ZIP members without extracting them."""

import argparse
from pathlib import Path
import re
from zipfile import ZipFile

import pandas as pd


DATA_DIR = Path(r"D:\Downloads\archive\extracted\10.35097-1969\data\dataset")


def csv_members(archive, kind):
    members = {}
    for name in sorted(archive.namelist()):
        if name.lower().endswith(".csv"):
            match = re.fullmatch(rf"cell_{kind}_(P\d+_\d+_S\d+_C\d+)\.csv", Path(name).name)
            if not match or match[1] in members:
                raise ValueError(f"Unexpected or duplicate cell member: {name}")
            members[match[1]] = name
    return members


def inspect(directory, rows):
    for kind in ("eocv2", "plsv2"):
        with ZipFile(directory / f"cell_{kind}.zip") as archive:
            members = csv_members(archive, kind)
            name = next(name for cell, name in members.items() if cell.startswith("P001_1_"))
            headers = set()
            for member in members.values():
                with archive.open(member) as stream:
                    headers.add(stream.readline().rstrip())
            if len(headers) != 1:
                raise ValueError(f"{kind} has {len(headers)} distinct CSV headers")
            with archive.open(name) as stream:
                frame = pd.read_csv(stream, sep=";", low_memory=False)
            print(f"\n{kind}: {len(members)} CSVs with matching headers; {name}: {len(frame)} rows")
            print(frame.dtypes.to_string())
            print(frame.head(rows).to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--rows", type=int, default=2)
    args = parser.parse_args()
    inspect(args.data_dir, args.rows)
