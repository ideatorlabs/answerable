def main() -> None:  # pragma: no cover
    import sys

    from .cli import main as cli_main

    sys.exit(cli_main())


if __name__ == "__main__":  # pragma: no cover
    main()
