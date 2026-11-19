"""Read an explicit base token for sequential workflow tests, never auto-refresh failed writes."""


def patch_requirement(client, path, *, json):
    data = client.get(path).json()["data"]
    return client.patch(path, json=json, headers={"If-Match": data["content_etag"]})
