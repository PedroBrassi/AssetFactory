import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.server_launch import launch


def main():
    launch("hunyuan_mv")


if __name__ == "__main__":
    main()
