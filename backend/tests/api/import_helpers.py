"""Explicit client preview + human-confirm simulation for existing import regression cases."""


def confirmed_import(client, endpoint, **kwargs):
    assert endpoint.endswith("/import")
    preview = client.post(endpoint + "/preview", **kwargs)
    if preview.status_code != 200:
        return preview
    draft = preview.json()["data"]
    payload = {
        "preview_token": draft["preview_token"],
        "original_rows": draft["rows"],
        "edits": [
            {"row_id": row["id"], "content": row["fields"]["content"]}
            for row in draft["rows"]
            if row["selected"]
        ],
    }
    return client.post(endpoint + "/confirm", json=payload, headers=kwargs.get("headers", {}))
