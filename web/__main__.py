"""Start the website: python -m web"""
import os
from pathlib import Path
from threading import Lock


def read_env(path):
    if path.is_file():
        for line in path.read_text().splitlines():
            key, found, value = line.partition("=")
            if found and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def one_at_a_time(find):
    """Many visitors at once must not run many copies of the model's work."""
    lock = Lock()

    def wait_and_find(text):
        with lock:
            return find(text)

    return wait_and_find


def main():
    root = Path(__file__).parents[1]
    read_env(root / ".env")
    os.environ.setdefault("OMP_NUM_THREADS", "2")

    import uvicorn

    from mukhauta import Guard, Vault
    from mukhauta.names import AllNames

    from .app import POLICY, create_app
    from .brain import Groq

    env = os.environ.get
    master = env("MUKHAUTA_MASTER_KEY")
    key = env("GROQ_API_KEY")
    print("Loading the name models. This takes about 10 seconds...")
    store = Vault(env("DATA_FOLDER") or root / ".data", master) if master else None
    guard = Guard(name_finder=one_at_a_time(AllNames()), policy=POLICY, store=store)
    groq = Groq(key, env("GROQ_MODEL") or "openai/gpt-oss-20b") if key else None
    print("AI:", "Groq" if groq else "scripted replies (no GROQ_API_KEY in .env)")
    print("Data:", "encrypted vault" if master else "in memory only, gone when the site stops")
    app = create_app(guard, groq, live_per_day=int(env("LIVE_PER_DAY") or 80))
    uvicorn.run(app, host=env("HOST") or "127.0.0.1", port=int(env("PORT") or 8000), log_level="warning")


if __name__ == "__main__":
    main()
