import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="Build quarterly patent application panels from PatentsView and historical records."
    )
    parser.add_argument("--input-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/reconstruction"))
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--memory-limit", default="5GB")
    options = parser.parse_args()
    if options.threads < 1:
        parser.error("--threads must be positive")

    from .build import reconstruct

    try:
        reconstruct(options.input_dir, options.output_dir, options.threads, options.memory_limit)
    except (FileNotFoundError, ValueError) as exc:
        parser.exit(1, f"Reconstruction: {exc}\n")


if __name__ == "__main__":
    main()
