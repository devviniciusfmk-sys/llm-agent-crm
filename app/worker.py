"""Poll the local database queue until the process is stopped."""
from time import sleep

from .queue import run_once


def main() -> None:
    while True:
        if not run_once():
            sleep(1)


if __name__ == "__main__":
    main()
