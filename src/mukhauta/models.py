"""Download the language models once: python -m mukhauta.models"""

SPACY = "en_core_web_lg"
HINDI = {
    "repo_id": "onnx-community/gliner_multi_pii-v1",
    "revision": "2e0397a7e8a250d76c37122232b3cbde42c8d629",
    "allow_patterns": ["*.json", "*.model", "onnx/model_int8.onnx"],
}


def hindi_folder(download=False):
    from huggingface_hub import snapshot_download

    return snapshot_download(**HINDI, local_files_only=not download)


if __name__ == "__main__":
    import spacy.cli
    import spacy.util

    if not spacy.util.is_package(SPACY):
        spacy.cli.download(SPACY)
    print(hindi_folder(download=True))
