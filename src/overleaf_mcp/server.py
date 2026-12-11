"""Overleaf MCP server — exposes tools for project and file CRUD."""

import os
import sys

from mcp.server.fastmcp import FastMCP

from .client import OverleafClient

mcp = FastMCP("overleaf")

_client: OverleafClient | None = None


def _get_client() -> OverleafClient:
    global _client
    if _client is None:
        url = os.environ.get("OVERLEAF_URL", "http://localhost")
        email = os.environ.get("OVERLEAF_EMAIL", "")
        password = os.environ.get("OVERLEAF_PASSWORD", "")
        container = os.environ.get("OVERLEAF_CONTAINER", "sharelatex")
        mongo = os.environ.get("OVERLEAF_MONGO_CONTAINER", "mongo")
        if not email or not password:
            raise RuntimeError("OVERLEAF_EMAIL and OVERLEAF_PASSWORD must be set")
        _client = OverleafClient(url, email, password, container, mongo)
        _client.login()
    return _client


# ── Projects ────────────────────────────────────────────────────────────────


@mcp.tool()
def list_projects() -> list[dict]:
    """List all Overleaf projects accessible by the configured user."""
    return _get_client().list_projects()


@mcp.tool()
def create_project(name: str, template: str = "blank") -> dict:
    """
    Create a new Overleaf project.

    Args:
        name: Project name.
        template: "blank" (empty) or "example" (sample LaTeX doc).
    """
    return _get_client().create_project(name, template)


@mcp.tool()
def delete_project(project_id: str) -> str:
    """
    Permanently delete a project.

    Args:
        project_id: The project's _id (from list_projects).
    """
    _get_client().delete_project(project_id)
    return f"Project {project_id} deleted."


@mcp.tool()
def rename_project(project_id: str, new_name: str) -> str:
    """
    Rename a project.

    Args:
        project_id: The project's _id.
        new_name: New display name.
    """
    _get_client().rename_project(project_id, new_name)
    return f"Project renamed to '{new_name}'."


@mcp.tool()
def clone_project(project_id: str, new_name: str) -> dict:
    """
    Clone (copy) an existing project.

    Args:
        project_id: Source project _id.
        new_name: Name for the cloned project.
    """
    return _get_client().clone_project(project_id, new_name)


# ── File tree ────────────────────────────────────────────────────────────────


@mcp.tool()
def get_file_tree(project_id: str) -> list[dict]:
    """
    Return the full file tree of a project with IDs, paths, and types.

    Each entry: {"id": "...", "name": "...", "path": "/main.tex", "type": "doc" | "file"}

    Args:
        project_id: The project's _id.
    """
    return _get_client().get_file_tree(project_id)


# ── Docs (.tex and other text files) ─────────────────────────────────────────


@mcp.tool()
def read_doc(project_id: str, doc_id: str) -> str:
    """
    Read the text content of a document (.tex, .bib, etc.).

    Use get_file_tree to find doc_id values.

    Args:
        project_id: The project's _id.
        doc_id: The document's _id.
    """
    return _get_client().read_doc(project_id, doc_id)


@mcp.tool()
def write_doc(project_id: str, doc_id: str, content: str) -> dict:
    """
    Overwrite the content of an existing document.

    Args:
        project_id: The project's _id.
        doc_id: The document's _id (from get_file_tree).
        content: Full new content of the document.
    """
    client = _get_client()
    user_id = client.get_user_id()
    return client.write_doc(project_id, doc_id, content, user_id)


@mcp.tool()
def create_doc(project_id: str, name: str, folder_id: str | None = None) -> dict:
    """
    Create a new empty document in a project.

    Args:
        project_id: The project's _id.
        name: Filename (e.g. "chapter1.tex").
        folder_id: Parent folder _id. Omit to place in root.
    """
    return _get_client().create_doc(project_id, name, folder_id)


@mcp.tool()
def delete_doc(project_id: str, doc_id: str) -> str:
    """
    Delete a document from a project.

    Args:
        project_id: The project's _id.
        doc_id: The document's _id.
    """
    _get_client().delete_doc(project_id, doc_id)
    return f"Document {doc_id} deleted."


# ── Binary files (images, PDFs, etc.) ────────────────────────────────────────


@mcp.tool()
def read_file_base64(project_id: str, file_id: str) -> str:
    """
    Read a binary file and return its content as a base64-encoded string.

    Args:
        project_id: The project's _id.
        file_id: The file's _id (from get_file_tree, type="file").
    """
    import base64
    content = _get_client().read_file(project_id, file_id)
    return base64.b64encode(content).decode()


@mcp.tool()
def upload_file(project_id: str, local_path: str, filename: str | None = None, folder_id: str | None = None) -> dict:
    """
    Upload a local file into an Overleaf project.

    Args:
        project_id: The project's _id.
        local_path: Absolute path to the file on the local machine.
        filename: Override filename in Overleaf. Defaults to the file's basename.
        folder_id: Parent folder _id. Omit to place in root.
    """
    import os
    with open(local_path, "rb") as f:
        content = f.read()
    name = filename or os.path.basename(local_path)
    return _get_client().upload_file(project_id, name, content, folder_id)


@mcp.tool()
def delete_file(project_id: str, file_id: str) -> str:
    """
    Delete a binary file from a project.

    Args:
        project_id: The project's _id.
        file_id: The file's _id (type="file" from get_file_tree).
    """
    _get_client().delete_file(project_id, file_id)
    return f"File {file_id} deleted."


# ── Compile ──────────────────────────────────────────────────────────────────


@mcp.tool()
def compile_project(project_id: str) -> dict:
    """
    Trigger a LaTeX compilation and return the result (status and output files).

    Args:
        project_id: The project's _id.
    """
    return _get_client().compile(project_id)


# ── Entry point ──────────────────────────────────────────────────────────────


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
