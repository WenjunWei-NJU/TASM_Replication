"""Run the recovery analyses from reconstructed Parquet inputs."""

import argparse
from pathlib import Path

from .workflow import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("outputs/reconstruction"),
                        help="Directory with the reconstruction Parquet files")
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/recovery"),
                        help="Destination for the analysis CSV files")
    parser.add_argument("--repeats", type=int, default=500,
                        help="Number of arrival paths per simulation batch (default: 500)")
    parser.add_argument("--stratified-seed", type=int,
                        help="Random seed to enable the filing-quarter-stratified analysis")
    args = parser.parse_args()
    try:
        run(args.input_dir, args.output_dir, args.repeats, args.stratified_seed)
    except ValueError as error:
        parser.exit(2, f"recovery: {error}\n")
    if args.stratified_seed is None:
        print("Filing-quarter-stratified analysis requires --stratified-seed.")
    print(f"Recovery results written to {args.output_dir}")


if __name__ == "__main__":
    main()
