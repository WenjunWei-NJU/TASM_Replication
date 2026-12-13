"""Run staged screening from the reconstructed patent data."""

import argparse
from pathlib import Path

from . import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir', type=Path, required=True, help='Directory with the reconstructed Parquet inputs')
    parser.add_argument('--output-dir', type=Path, required=True, help='Directory for the screening outputs')
    args = parser.parse_args()
    try:
        run(args.input_dir / 'historical_panel.parquet', args.input_dir / 'formal_applications.parquet', args.output_dir)
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
