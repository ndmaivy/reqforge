"""Explicit maintenance: expire only one uploader's unconfirmed files in one Project.

Run with a deliberately configured DATABASE_URL and --project-id/--user-id. No startup
cleanup and no available-document deletion. At most 100 expired rows per invocation.
"""


def main():
    import argparse
    from uuid import UUID

    from app.core.config import get_settings
    from app.db.models.enums import ProjectRole
    from app.db.session import create_db_engine, create_session_factory
    from app.modules.documents.service import DocumentService

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", type=UUID, required=True)
    parser.add_argument("--user-id", type=UUID, required=True)
    args = parser.parse_args()
    engine = create_db_engine(get_settings().database_url)
    try:
        with create_session_factory(engine)() as session:
            service = DocumentService(session)
            service.gate(args.project_id, args.user_id, ProjectRole.EDITOR)
            service.purge_expired(args.project_id, args.user_id)
            session.commit()
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
