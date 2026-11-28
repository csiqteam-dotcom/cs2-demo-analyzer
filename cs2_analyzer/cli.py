import argparse

from cs2_analyzer.metrics import compute_player_stats, stats_to_dataframe
from cs2_analyzer.parser import parse_demo


def main(argv=None):
    argument_parser = argparse.ArgumentParser(
        prog="cs2-analyzer-cli",
        description="Analyze a Counter-Strike 2 demo file offline.",
    )
    argument_parser.add_argument("demo", help="Path to the .dem file")
    argument_parser.add_argument(
        "--rounds",
        nargs="+",
        type=int,
        help="Only include these 1-based round numbers",
    )
    args = argument_parser.parse_args(argv)

    demo = parse_demo(args.demo)
    print(f"File: {demo.path}")
    print(f"Map: {demo.map_name}")
    print(f"Rounds: {demo.rounds}")
    if demo.warnings:
        print("Warnings:")
        for warning in demo.warnings:
            print(f"  - {warning}")

    stats = compute_player_stats(demo, args.rounds)
    print(stats_to_dataframe(stats).to_string(index=False))
    return 0


if __name__ == "__main__":
    main()