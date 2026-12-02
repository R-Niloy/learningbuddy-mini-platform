import argparse
import json
import logging
import secrets
from pathlib import Path

from .config import Settings
from .store import Store


def main():
    parser = argparse.ArgumentParser(
        description="Run the standalone LearningBuddy mini platform."
    )
    parser.add_argument("command", choices=["bootstrap", "serve", "schema"])
    parser.add_argument("--port", type=int, default=3072)
    parser.add_argument("--credentials-file", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.command == "bootstrap":
        if args.credentials_file and args.credentials_file.exists():
            parser.error(
                "The credentials file already exists; choose a new private file."
            )
        store = Store(settings.database)
        credentials = {}
        for name, role in (("learner", "learner"), ("admin", "admin")):
            if not store.user_by_name(name):
                password = secrets.token_urlsafe(15)
                store.create_user(name, password, role)
                credentials[name] = password
        if args.credentials_file:
            args.credentials_file.parent.mkdir(parents=True, exist_ok=True)
            with args.credentials_file.open("x", encoding="utf-8") as stream:
                json.dump(credentials, stream, indent=2)
            print("New local credentials written to the requested private file.")
        else:
            print(
                json.dumps(credentials, indent=2)
                if credentials
                else "Accounts already exist; no passwords were changed."
            )
    elif args.command == "schema":
        from .api import create_app

        schema = json.dumps(create_app(settings).openapi(), indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(schema, encoding="utf-8")
            print("OpenAPI schema written.")
        else:
            print(schema)
    else:
        import uvicorn

        from .api import create_app

        logging.basicConfig(level=logging.INFO, format="%(message)s")
        uvicorn.run(
            create_app(settings), host="127.0.0.1", port=args.port, access_log=False
        )


if __name__ == "__main__":
    main()
