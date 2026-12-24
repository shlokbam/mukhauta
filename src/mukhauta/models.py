"""Download the language models once: mukhauta setup"""
import os
import sys

SPACY = "en_core_web_lg"
# Not the smaller int8 file: on some Intel and AMD processors it calls every
# word a name.
HINDI = {
    "repo_id": "onnx-community/gliner_multi_pii-v1",
    "revision": "2e0397a7e8a250d76c37122232b3cbde42c8d629",
    "allow_patterns": ["*.json", "*.model", "onnx/model_fp16.onnx"],
}


def hindi_folder(download=False):
    from huggingface_hub import snapshot_download

    return snapshot_download(**HINDI, local_files_only=not download)


def download():
    import spacy.cli
    import spacy.util

    if not spacy.util.is_package(SPACY):
        # Without pip, spaCy uses uv, which has to be told which Python to install into.
        os.environ["UV_PYTHON"] = sys.executable
        spacy.cli.download(SPACY)
    print(hindi_folder(download=True))


if __name__ == "__main__":
    download()
